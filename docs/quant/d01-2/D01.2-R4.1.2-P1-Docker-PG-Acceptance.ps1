# D01.2-R4.1.2-P1 Docker PostgreSQL acceptance (owner PC, PS 5.1)
# DOCKER_POSTGRESQL_GATE=BLOCKED / NOT_RUN until run on the owner PC
# and the log is returned. Embedded pgserver does NOT substitute.
#
# Safety contract:
# - Business DB: read-only identity checks + one consistent-snapshot
#   backup (REPEATABLE READ + pg_export_snapshot + pg_dump --snapshot)
#   only. Never migrated, downgraded, stopped, or deleted.
# - Candidate, migration, and concurrency tests run ONLY against an
#   isolated temporary PostgreSQL container on an isolated network,
#   with a random per-run password. They hold no business credential
#   and have no network path to the business database.
# - Every candidate container run overrides --entrypoint explicitly;
#   the application never auto-starts or auto-migrates anything.
# - Log output never enters the pipeline: Invoke-Native returns only
#   the command result object (StdOut / StdErr / ExitCode separated).
#   Normal stderr text is not a failure; only the exit code decides.
# - Passwords never appear in argv or logs. Credential files get an
#   ACL restricted to the current user BEFORE content is written,
#   and are deleted in finally.
# - Backup, log, and artifacts live in a controlled directory
#   OUTSIDE the Git work tree. Build contexts are minimal copies;
#   the project directory (with .env / backups) is never a context.
# - Assertions, not printed SQL. Any failure stops the flow. Final
#   PASS prints only after main flow AND cleanup both succeed.
param(
  [string]$ProjectDir = (Join-Path $env:USERPROFILE "lianghua-s023-review"),
  [string]$ComposeProject = "lianghua-s023",
  [string[]]$ComposeFiles = @("docker-compose.yml", "compose.s023.local.yml"),
  [string]$DbService = "db",
  [string]$ExpectedDbName = "",
  [string]$ExpectedHead = "0015_quant2_d012_r411",
  [switch]$PreflightOnly
)
$ErrorActionPreference = "Stop"

$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Rand = Get-Random -Minimum 100000 -Maximum 999999
$RunId = $Stamp.Replace("-", "") + "-" + $Rand
$ControlRoot = Join-Path $env:LOCALAPPDATA "lianghua-d012-r412p1"
$ControlDir = Join-Path $ControlRoot $RunId
$Log = Join-Path $ControlDir "acceptance.log"
$TestDb = "r412p1_accept_" + $Rand
$RestoreDb = $TestDb + "_restore"
$PgContainer = "r412p1-pg-" + $RunId
$Network = "r412p1-net-" + $RunId
$CandidateImage = "lianghua-r412p1-candidate:" + $RunId
$TestImage = "lianghua-r412p1-candidate-test:" + $RunId
$script:Secret = ""
$script:IsoSecret = ""
$script:CredFiles = @()
$script:PgStarted = $false
$script:NetworkCreated = $false
$script:MainOk = $false
$script:CleanupOk = $false
$script:Failure = ""
$script:BizContainer = ""
$script:PgVolumes = @()
$script:BizVolumes = @()
$script:BizTmpFiles = @()
$script:RetainedBackup = ""

New-Item -ItemType Directory -Force -Path $ControlDir | Out-Null

function Protect-Text($Text) {
  $t = [string]$Text
  if ($script:Secret) { $t = $t.Replace($script:Secret, "***") }
  if ($script:IsoSecret) { $t = $t.Replace($script:IsoSecret, "***") }
  $t = $t -replace 'postgresql(\+psycopg)?://[^@\s]+@', 'postgresql://***@'
  $t = $t -replace '(?i)(password|passwd|token|secret)\s*=\s*\S+', '$1=***'
  return $t
}
# Host stream + file only. Never emits to the pipeline, so callers'
# return values cannot be polluted by log text.
function Log-Line($Text) {
  $line = Protect-Text $Text
  Write-Host $line
  Add-Content -Path $Log -Value $line -Encoding ASCII
}
function Assert-True($Cond, $Name) {
  if (-not $Cond) { throw ("ASSERT FAILED: " + $Name) }
  Log-Line ("ASSERT PASS: " + $Name)
}
function Quote-Arg([string]$Arg) {
  if ($Arg.Contains('"')) { throw "argument contains a double quote" }
  if ($Arg -match '\s' -or $Arg -eq "") { return ('"' + $Arg + '"') }
  return $Arg
}
# Runs one native command with stdout, stderr, and exit code kept
# strictly separate. Returns ONLY the result object. Normal stderr
# output (docker build progress, alembic logging) is logged, never
# treated as failure; the exit code alone decides.
function Invoke-Native {
  param(
    [string]$Name,
    [string]$FilePath,
    [string[]]$Arguments,
    [int[]]$AllowExit = @(0)
  )
  Log-Line ("=== " + $Name + " ===")
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = $FilePath
  $psi.Arguments = (($Arguments | ForEach-Object { Quote-Arg $_ }) -join " ")
  $psi.UseShellExecute = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.CreateNoWindow = $true
  $proc = New-Object System.Diagnostics.Process
  $proc.StartInfo = $psi
  try {
    [void]$proc.Start()
  } catch {
    throw ("STEP FAILED TO START: " + $Name + " " +
      (Protect-Text $_.Exception.Message))
  }
  $outTask = $proc.StandardOutput.ReadToEndAsync()
  $errTask = $proc.StandardError.ReadToEndAsync()
  $proc.WaitForExit()
  $stdout = $outTask.Result
  $stderr = $errTask.Result
  $code = $proc.ExitCode
  foreach ($line in ($stdout -split "`r?`n")) {
    if ($line -ne "") { Log-Line ("stdout: " + $line) }
  }
  foreach ($line in ($stderr -split "`r?`n")) {
    if ($line -ne "") { Log-Line ("stderr: " + $line) }
  }
  Log-Line ("exit=" + $code + " step=" + $Name)
  if ($AllowExit -notcontains $code) {
    throw ("STEP FAILED: " + $Name + " exit=" + $code)
  }
  return [pscustomobject]@{
    StdOut = $stdout; StdErr = $stderr; ExitCode = $code }
}
function Compose-Args {
  $a = @("compose", "-p", $ComposeProject)
  foreach ($f in $ComposeFiles) { $a += @("-f", $f) }
  return $a
}
function Invoke-Compose($Name, [string[]]$Rest) {
  $a = Compose-Args
  return Invoke-Native $Name "docker" ($a + $Rest)
}
# SQL on the ISOLATED instance only, via its own container socket.
function Iso-Sql($Db, $Sql) {
  if ($Db -notmatch '^[A-Za-z0-9_]+$') { throw "unsafe db name" }
  $r = Invoke-Native ("iso sql db=" + $Db) "docker" @(
    "exec", $PgContainer, "psql", "-v", "ON_ERROR_STOP=1",
    "-U", "accept_admin", "-d", $Db, "-tAc", $Sql)
  return $r.StdOut.Trim()
}
# Read-only SQL on the business DB container (identity/counts only).
function Biz-Sql($Db, $User, $Sql) {
  if ($Db -notmatch '^[A-Za-z0-9_]+$') { throw "unsafe db name" }
  if ($User -notmatch '^[A-Za-z0-9_]+$') { throw "unsafe db user" }
  $r = Invoke-Native ("business read-only sql db=" + $Db) "docker" @(
    "exec", $script:BizContainer, "psql", "-v", "ON_ERROR_STOP=1",
    "-U", $User, "-d", $Db, "-tAc", $Sql)
  return $r.StdOut.Trim()
}

# ---- acceptance helper programs (written to the controlled dir,
# mounted read-only; no inline python, no multi-layer escaping) ----
$script:HelperDir = Join-Path $ControlDir "helpers"
New-Item -ItemType Directory -Force -Path $script:HelperDir | Out-Null

$identityPy = @'
import os
import sys

import sqlalchemy as sa

key = sys.argv[1]
expected_db = sys.argv[2]
url = os.environ[key]
engine = sa.create_engine(url)
with engine.connect() as conn:
    db = conn.execute(sa.text("select current_database()")).scalar()
    addr = conn.execute(sa.text("select inet_server_addr()")).scalar()
engine.dispose()
print(db)
if db != expected_db:
    sys.stderr.write("identity mismatch: got %r expected %r\n"
                     % (db, expected_db))
    sys.exit(3)
if addr is None:
    sys.stderr.write("no server address: not a TCP connection\n")
    sys.exit(4)
'@
Set-Content -Path (Join-Path $script:HelperDir "identity.py") `
  -Encoding ASCII -Value $identityPy

$verifyManifestPy = @'
import hashlib
import sys

manifest_path = sys.argv[1]
mode = sys.argv[2]  # image | tests
bad = []
checked = 0
for line in open(manifest_path).read().splitlines():
    if not line.strip():
        continue
    digest, rel = line.split("  ", 1)
    if mode == "image":
        if not (rel.startswith("backend/app/")
                or rel.startswith("backend/alembic/")):
            continue
        path = "/app/" + rel[len("backend/"):]
    else:
        if not rel.startswith("backend/tests/"):
            continue
        path = "/app/" + rel[len("backend/"):]
    try:
        data = open(path, "rb").read()
    except OSError:
        bad.append(rel + " MISSING")
        continue
    checked += 1
    if hashlib.sha256(data).hexdigest() != digest:
        bad.append(rel)
print("checked", checked, "bad", bad)
sys.exit(1 if bad or checked < 5 else 0)
'@
Set-Content -Path (Join-Path $script:HelperDir "verify_manifest.py") `
  -Encoding ASCII -Value $verifyManifestPy

$checkJunitPy = @'
import sys
import xml.etree.ElementTree as ET

junit_path = sys.argv[1]
nodes_path = sys.argv[2]
expected = [ln.strip() for ln in open(nodes_path) if ln.strip()]
root = ET.parse(junit_path).getroot()
seen = {}
for case in root.iter("testcase"):
    classname = case.get("classname", "")
    name = case.get("name", "")
    module = classname.replace(".", "/") + ".py"
    node = module + "::" + name
    status = "passed"
    for child in case:
        if child.tag in ("failure", "error", "skipped"):
            status = child.tag
    seen[node] = status
problems = []
for node in expected:
    if node not in seen:
        problems.append(node + " NOT_EXECUTED")
    elif seen[node] != "passed":
        problems.append(node + " " + seen[node].upper())
print("expected", len(expected), "seen", len(seen),
      "problems", problems)
sys.exit(1 if problems else 0)
'@
Set-Content -Path (Join-Path $script:HelperDir "check_junit.py") `
  -Encoding ASCII -Value $checkJunitPy

# Structured constraint reconciliation. Records are unit-separator
# joined: schema, owner kind, owner schema, owner name, constraint
# name, type, validated, deferrable, deferred, hex definition.
# Only ONE finite equivalence is normalized, in CHECK constraints:
#   ANY ((ARRAY['a'::character varying, ...])::text[])
#   ANY (ARRAY[('a'::character varying)::text, ...])
# for unbounded-varchar string literals. Field name, operator,
# the full literal list, and both conversion types are preserved
# in the canonical form. Anything unrecognized compares strictly.
$constraintReconcilePy = @'
import hashlib
import sys

SEP = chr(31)
FIELD_NAMES = ["schema", "owner_kind", "owner_schema",
               "owner_name", "conname", "contype", "convalidated",
               "condeferrable", "condeferred", "definition"]


def parse_records(path):
    records = {}
    problems = []
    text = open(path, encoding="utf-8-sig").read()
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split(SEP)
        if len(parts) != len(FIELD_NAMES):
            problems.append("bad record field count %d: %r"
                            % (len(parts), line[:120]))
            continue
        rec = dict(zip(FIELD_NAMES, parts))
        try:
            rec["definition"] = bytes.fromhex(
                rec["definition"]).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            problems.append("bad hex definition: %r" % line[:120])
            continue
        key = (rec["schema"], rec["owner_kind"],
               rec["owner_schema"], rec["owner_name"],
               rec["conname"])
        if key in records:
            problems.append("duplicate constraint key %r" % (key,))
            continue
        records[key] = rec
    return records, problems


def parse_literal(s, i):
    if i >= len(s) or s[i] != "'":
        return None
    j = i + 1
    while j < len(s):
        if s[j] == "'":
            if j + 1 < len(s) and s[j + 1] == "'":
                j += 2
                continue
            return s[i:j + 1], j + 1
        j += 1
    return None


def canonical_any(literals):
    elems = ", ".join(
        lit + "::character varying->text" for lit in literals)
    return "ANY (ARRAY[" + elems + "])"


def try_parse_any(s, i):
    # Form A: ANY ((ARRAY['a'::character varying, ...])::text[])
    prefix_a = "ANY ((ARRAY["
    if s.startswith(prefix_a, i):
        pos = i + len(prefix_a)
        literals = []
        while True:
            parsed = parse_literal(s, pos)
            if parsed is None:
                return None
            lit, pos = parsed
            if not s.startswith("::character varying", pos):
                return None
            pos += len("::character varying")
            literals.append(lit)
            if s.startswith(", ", pos):
                pos += 2
                continue
            if s.startswith("])::text[])", pos):
                return canonical_any(literals), pos + len("])::text[])")
            return None
    # Form B: ANY (ARRAY[('a'::character varying)::text, ...])
    prefix_b = "ANY (ARRAY["
    if s.startswith(prefix_b, i):
        pos = i + len(prefix_b)
        literals = []
        while True:
            if pos >= len(s) or s[pos] != "(":
                return None
            parsed = parse_literal(s, pos + 1)
            if parsed is None:
                return None
            lit, pos = parsed
            suffix = "::character varying)::text"
            if not s.startswith(suffix, pos):
                return None
            pos += len(suffix)
            literals.append(lit)
            if s.startswith(", ", pos):
                pos += 2
                continue
            if s.startswith("])", pos):
                return canonical_any(literals), pos + 2
            return None
    return None


def normalize_definition(definition, contype):
    if contype != "c":
        return definition
    out = []
    i = 0
    while i < len(definition):
        if definition[i] == "'":
            parsed = parse_literal(definition, i)
            if parsed is None:
                out.append(definition[i:])
                break
            lit, i = parsed
            out.append(lit)
            continue
        if definition.startswith("ANY (", i):
            parsed = try_parse_any(definition, i)
            if parsed is not None:
                canon, i = parsed
                out.append(canon)
                continue
        out.append(definition[i])
        i += 1
    return "".join(out)


def canonical_line(rec, normalized):
    parts = []
    for name in FIELD_NAMES:
        value = rec[name]
        if name == "definition" and normalized:
            value = normalize_definition(value, rec["contype"])
        parts.append(value)
    return SEP.join(parts)


def digest(records, normalized):
    lines = [canonical_line(records[key], normalized)
             for key in sorted(records)]
    blob = "\n".join(lines).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def main():
    business, problems = parse_records(sys.argv[1])
    restored, more = parse_records(sys.argv[2])
    problems += more
    print("constraint_count_business=%d" % len(business))
    print("constraint_count_restore=%d" % len(restored))
    print("constraint_raw_digest_business=%s"
          % digest(business, False))
    print("constraint_raw_digest_restore=%s"
          % digest(restored, False))
    print("constraint_normalized_digest_business=%s"
          % digest(business, True))
    print("constraint_normalized_digest_restore=%s"
          % digest(restored, True))
    equivalent = []
    mismatches = list(problems)
    for key in sorted(set(business) | set(restored)):
        label = ".".join(key)
        if key not in business:
            mismatches.append(label + " MISSING_IN_BUSINESS")
            continue
        if key not in restored:
            mismatches.append(label + " MISSING_IN_RESTORE")
            continue
        b = business[key]
        r = restored[key]
        if canonical_line(b, True) == canonical_line(r, True):
            if canonical_line(b, False) != canonical_line(r, False):
                equivalent.append(label)
            continue
        diffs = []
        for name in FIELD_NAMES:
            bv = b[name]
            rv = r[name]
            if name == "definition":
                bv = normalize_definition(bv, b["contype"])
                rv = normalize_definition(rv, r["contype"])
            if bv != rv:
                diffs.append("%s business=%r restore=%r"
                             % (name, b[name], r[name]))
        mismatches.append(label + " DIFF " + "; ".join(diffs))
    print("constraint_equivalent_count=%d" % len(equivalent))
    for label in equivalent:
        print("EQUIVALENT " + label)
    print("constraint_mismatch_count=%d" % len(mismatches))
    for item in mismatches:
        print("MISMATCH " + item)
    if mismatches:
        print("CONSTRAINT_RECONCILE_FAIL")
        return 1
    print("CONSTRAINT_RECONCILE_PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
'@
Set-Content -Path (Join-Path $script:HelperDir `
  "constraint_reconcile.py") -Encoding ASCII `
  -Value $constraintReconcilePy

# Fixed required test nodes: PG concurrency (two connections) plus
# authority/BSE/A-B-A. Verified from JUnit XML, never from keyword-filter counts.
$script:RequiredNodes = @(
  "tests/test_quant2_d012_r411.py::test_r411_pg_concurrent_same_payload_same_authority",
  "tests/test_quant2_d012_r411.py::test_r411_pg_concurrent_same_payload_different_authority",
  "tests/test_quant2_d012_r411.py::test_r411_pg_concurrent_different_payloads_no_fork",
  "tests/test_quant2_d012_r411.py::test_r411_pg_non_predecessor_integrity_error_not_swallowed",
  "tests/test_quant2_d012_r4.py::test_r41_pg_concurrent_review_one_terminal",
  "tests/test_quant2_d012_r4.py::test_r41_pg_review_rollback_and_db_error_no_partial",
  "tests/test_quant2_d012_r4.py::test_r41_pg_concurrent_identical_ingest_no_duplicate",
  "tests/test_quant2_d012_r4.py::test_r41_pg_concurrent_different_payloads_linear_chain",
  "tests/test_quant2_d012_r411.py::test_r411_bse_verified_announcement_still_not_admitted",
  "tests/test_quant2_d012_r411.py::test_r411_aba_pit_version_identity_and_available",
  "tests/test_quant2_d012_r411.py::test_r411_authority_upgrade_then_no_silent_downgrade"
)
$script:NodesFile = Join-Path $script:HelperDir "required_nodes.txt"
Set-Content -Path $script:NodesFile -Encoding ASCII `
  -Value $script:RequiredNodes

function Assert-ScriptSyntax {
  $tokens = $null
  $errors = $null
  [void][System.Management.Automation.Language.Parser]::ParseFile(
    $PSCommandPath, [ref]$tokens, [ref]$errors)
  Log-Line ("powershell_version=" + $PSVersionTable.PSVersion.ToString())
  Log-Line ("script_syntax_errors=" + $errors.Count)
  foreach ($e in $errors) { Log-Line ("syntax: " + $e.Message) }
  Assert-True ($errors.Count -eq 0) "PowerShell Parser reports 0 syntax errors"
}

function Build-Manifest {
  $roots = @("backend/app", "backend/alembic", "backend/tests")
  $files = @()
  foreach ($root in $roots) {
    $files += Get-ChildItem (Join-Path $ProjectDir $root) -Recurse `
      -File -Filter *.py |
      Where-Object { $_.FullName -notmatch '__pycache__' }
  }
  foreach ($rel in @("backend/Dockerfile", "backend/requirements.txt",
                     "backend/requirements-dev.txt",
                     "backend/alembic.ini", "backend/pyproject.toml",
                     ".env.example")) {
    $p = Join-Path $ProjectDir $rel
    if (Test-Path $p) { $files += Get-Item $p }
  }
  $lines = @()
  foreach ($file in ($files | Sort-Object FullName)) {
    $rel = $file.FullName.Substring($ProjectDir.Length + 1)
    $rel = $rel.Replace([string][char]92, "/")
    $h = (Get-FileHash $file.FullName -Algorithm SHA256).Hash.ToLower()
    $lines += ($h + "  " + $rel)
  }
  # Acceptance script + helpers are part of the candidate manifest.
  $scriptHash = (Get-FileHash $PSCommandPath `
    -Algorithm SHA256).Hash.ToLower()
  $lines += ($scriptHash +
    "  acceptance/D01.2-R4.1.2-P1-Docker-PG-Acceptance.ps1")
  foreach ($helper in @("identity.py", "verify_manifest.py",
                        "check_junit.py", "constraint_reconcile.py",
                        "required_nodes.txt")) {
    $hp = Join-Path $script:HelperDir $helper
    $hh = (Get-FileHash $hp -Algorithm SHA256).Hash.ToLower()
    $lines += ($hh + "  acceptance/" + $helper)
  }
  foreach ($must in @("backend/alembic/env.py",
                      "backend/tests/conftest.py",
                      "backend/pyproject.toml",
                      "backend/requirements-dev.txt",
                      "backend/Dockerfile")) {
    $found = $false
    foreach ($line in $lines) {
      if ($line.EndsWith("  " + $must)) { $found = $true }
    }
    Assert-True $found ("manifest contains " + $must)
  }
  Assert-True ($lines.Count -ge 60) "manifest covers >=60 files"
  $script:ManifestFile = Join-Path $ControlDir "manifest.txt"
  Set-Content -Path $script:ManifestFile -Encoding ASCII -Value $lines
  $script:ManifestHash = (Get-FileHash $script:ManifestFile `
    -Algorithm SHA256).Hash.ToLower()
  Log-Line ("manifest_files=" + $lines.Count +
    " manifest_sha256=" + $script:ManifestHash)
}

function New-CredentialFile($Name, [string[]]$Lines) {
  $path = Join-Path $ControlDir $Name
  # Create empty, restrict ACL first, only then write secrets.
  New-Item -ItemType File -Force -Path $path | Out-Null
  $r = Invoke-Native ("restrict credential ACL " + $Name) "icacls" @(
    $path, "/inheritance:r", "/grant:r", ($env:USERNAME + ":F"))
  Set-Content -Path $path -Encoding ASCII -Value $Lines
  $script:CredFiles += $path
  return $path
}

try {
  Log-Line ("run_id=" + $RunId + " control_dir=" + $ControlDir)
  Assert-True (-not $ControlDir.StartsWith($ProjectDir)) `
    "controlled dir is outside the Git work tree"
  Assert-ScriptSyntax
  Assert-True (Test-Path $ProjectDir) "project dir exists"
  Set-Location $ProjectDir
  foreach ($f in $ComposeFiles) {
    Assert-True (Test-Path (Join-Path $ProjectDir $f)) `
      ("compose file exists " + $f)
  }
  Assert-True (Test-Path (Join-Path $ProjectDir ".env")) ".env exists"
  Assert-True (Test-Path (Join-Path $ProjectDir "backend/Dockerfile")) `
    "backend Dockerfile exists"
  $dockerVer = Invoke-Native "docker version" "docker" @(
    "version", "--format", "{{.Server.Version}}")
  Log-Line ("docker_server_version=" + $dockerVer.StdOut.Trim())
  Build-Manifest

  if ($PreflightOnly) {
    Log-Line "PREFLIGHT ONLY: no database write, no backup, no container created"
    Log-Line "DOCKER_POSTGRESQL_PREFLIGHT_PASS"
    Log-Line ("log=" + $Log)
    exit 0
  }

  # ---- business DB identity (read-only) ----
  $envMap = @{}
  foreach ($line in Get-Content (Join-Path $ProjectDir ".env")) {
    if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$') {
      $envMap[$Matches[1]] = $Matches[2].Trim('"').Trim("'")
    }
  }
  foreach ($k in @("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")) {
    Assert-True ($envMap.ContainsKey($k) -and $envMap[$k]) `
      ("env has " + $k)
  }
  $script:Secret = $envMap["POSTGRES_PASSWORD"]
  $BusinessDb = $envMap["POSTGRES_DB"]
  $BusinessUser = $envMap["POSTGRES_USER"]
  if ($ExpectedDbName) {
    Assert-True ($ExpectedDbName -eq $BusinessDb) `
      "ExpectedDbName matches .env POSTGRES_DB"
  }
  Assert-True ($TestDb -ne $BusinessDb) "temp db differs from business db"
  $ps = Invoke-Compose "compose ps db" @("ps", "-q", $DbService)
  $script:BizContainer = $ps.StdOut.Trim()
  Assert-True ($script:BizContainer -match '^[0-9a-f]{12,64}$') `
    "business db container found"
  $bizImage = (Invoke-Native "inspect business db image" "docker" @(
    "inspect", "-f", "{{.Image}}", $script:BizContainer)).StdOut.Trim()
  Assert-True ($bizImage -ne "") "business db image id known"
  $actualDb = Biz-Sql $BusinessDb $BusinessUser `
    "select current_database()"
  Assert-True ($actualDb -eq $BusinessDb) `
    "business db identity current_database matches .env"
  $pgVersion = Biz-Sql $BusinessDb $BusinessUser "show server_version"
  Log-Line ("business_postgres_version=" + $pgVersion)
  Assert-True ($pgVersion -match '^1[5-9]\.') `
    "postgres major version >= 15"

  # ---- isolated network + isolated PostgreSQL instance ----
  $script:IsoSecret = ([guid]::NewGuid().ToString("N") +
    [guid]::NewGuid().ToString("N"))
  $pgCred = New-CredentialFile "pg-cred.env" @(
    "POSTGRES_USER=accept_admin",
    ("POSTGRES_PASSWORD=" + $script:IsoSecret),
    "POSTGRES_DB=postgres")
  [void](Invoke-Native "create isolated acceptance network" "docker" @(
    "network", "create", "--label", ("r412p1.run=" + $RunId), $Network))
  $script:NetworkCreated = $true
  [void](Invoke-Native "start isolated postgres" "docker" @(
    "run", "-d", "--name", $PgContainer, "--network", $Network,
    "--label", ("r412p1.run=" + $RunId),
    "--env-file", $pgCred, $bizImage))
  $script:PgStarted = $true
  function Volume-Names($Container) {
    $m = (Invoke-Native "inspect container mounts" "docker" @(
      "inspect", "-f",
      "{{range .Mounts}}{{.Type}}:{{.Name}} {{end}}",
      $Container)).StdOut.Trim()
    $names = @()
    foreach ($tok in ($m -split "\s+")) {
      if ($tok -like "volume:*") {
        $n = $tok.Substring(7)
        if ($n) { $names += $n }
      }
    }
    return $names
  }
  $script:PgVolumes = @(Volume-Names $PgContainer)
  $script:BizVolumes = @(Volume-Names $script:BizContainer)
  foreach ($v in $script:PgVolumes) {
    Assert-True ($script:BizVolumes -notcontains $v) `
      "isolated volume is not a business volume"
  }
  Log-Line ("isolated_volumes=" +
    ($script:PgVolumes -join ","))
  $ready = $false
  for ($i = 0; $i -lt 60; $i++) {
    $r = Invoke-Native "wait isolated postgres ready" "docker" @(
      "exec", $PgContainer, "pg_isready", "-U", "accept_admin") `
      -AllowExit @(0, 1, 2)
    if ($r.ExitCode -eq 0) { $ready = $true; break }
    Start-Sleep -Seconds 2
  }
  Assert-True $ready "isolated postgres became ready"
  $isoNets = (Invoke-Native "inspect isolated networks" "docker" @(
    "inspect", "-f",
    "{{range `$k,`$v := .NetworkSettings.Networks}}{{`$k}} {{end}}",
    $PgContainer)).StdOut.Trim()
  Assert-True ($isoNets -eq $Network) `
    "isolated postgres is only on the acceptance network"
  $bizNets = (Invoke-Native "inspect business networks" "docker" @(
    "inspect", "-f",
    "{{range `$k,`$v := .NetworkSettings.Networks}}{{`$k}} {{end}}",
    $script:BizContainer)).StdOut
  Assert-True ($bizNets -notmatch [regex]::Escape($Network)) `
    "business db is not on the acceptance network"
  [void](Iso-Sql "postgres" ("CREATE DATABASE " + $TestDb))
  [void](Iso-Sql "postgres" ("CREATE DATABASE " + $RestoreDb))
  Log-Line ("isolated_test_db=" + $TestDb + " restore_db=" + $RestoreDb)

  # ---- minimal build context (never the project directory) ----
  $ctx = Join-Path $ControlDir "buildctx"
  New-Item -ItemType Directory -Force -Path $ctx | Out-Null
  Copy-Item (Join-Path $ProjectDir "backend/Dockerfile") $ctx
  Copy-Item (Join-Path $ProjectDir "backend/requirements.txt") $ctx
  Copy-Item (Join-Path $ProjectDir "backend/alembic.ini") $ctx
  Copy-Item (Join-Path $ProjectDir "backend/app") `
    (Join-Path $ctx "app") -Recurse
  Copy-Item (Join-Path $ProjectDir "backend/alembic") `
    (Join-Path $ctx "alembic") -Recurse
  Get-ChildItem $ctx -Recurse -Directory -Filter "__pycache__" |
    Remove-Item -Recurse -Force
  $leaks = @(Get-ChildItem $ctx -Recurse -File |
    Where-Object { $_.Name -eq ".env" -or $_.Extension -eq ".dump" `
      -or $_.Extension -eq ".db" })
  Assert-True ($leaks.Count -eq 0) `
    "build context contains no .env, dump, or database file"
  # Context copies must hash-match the host manifest entries.
  $ctxBad = @()
  foreach ($line in Get-Content $script:ManifestFile) {
    $parts = $line -split "  ", 2
    $rel = $parts[1]
    if ($rel.StartsWith("backend/app/") -or
        $rel.StartsWith("backend/alembic/")) {
      $ctxFile = Join-Path $ctx $rel.Substring("backend/".Length)
      if (-not (Test-Path $ctxFile)) { $ctxBad += $rel; continue }
      $ch = (Get-FileHash $ctxFile -Algorithm SHA256).Hash.ToLower()
      if ($ch -ne $parts[0]) { $ctxBad += $rel }
    }
  }
  Assert-True ($ctxBad.Count -eq 0) `
    "build context source hashes match host manifest"
  [void](Invoke-Native "build candidate image (minimal context)" `
    "docker" @("build", "--label",
      ("r412p1.manifest.sha256=" + $script:ManifestHash),
      "-t", $CandidateImage, $ctx))
  $imgJson = (Invoke-Native "inspect candidate image" "docker" @(
    "image", "inspect", $CandidateImage)).StdOut
  $img = ($imgJson | ConvertFrom-Json)[0]
  Log-Line ("image_entrypoint=" + ($img.Config.Entrypoint -join " "))
  Log-Line ("image_cmd=" + ($img.Config.Cmd -join " "))
  Log-Line ("image_workdir=" + $img.Config.WorkingDir)
  Assert-True ($img.Config.Labels.'r412p1.manifest.sha256' -eq `
    $script:ManifestHash) "image manifest label matches host manifest"

  # Candidate credentials: isolated instance only, random password.
  $isoUrl = "postgresql+psycopg://accept_admin:" + $script:IsoSecret +
    "@" + $PgContainer + ":5432/" + $TestDb
  $candCred = New-CredentialFile "candidate-cred.env" @(
    ("DATABASE_URL=" + $isoUrl),
    ("MIGRATION_DATABASE_URL=" + $isoUrl),
    ("TEST_DATABASE_URL=" + $isoUrl),
    ("R411_TEST_PG_URL=" + $isoUrl),
    ("R41_TEST_PG_URL=" + $isoUrl))
  $helperMount = $script:HelperDir + ":/accept:ro"
  $manifestMount = $script:ManifestFile + ":/accept-manifest.txt:ro"
  $testsMount = (Join-Path $ProjectDir "backend/tests") + ":/app/tests:ro"
  $outDir = Join-Path $ControlDir "out"
  New-Item -ItemType Directory -Force -Path $outDir | Out-Null
  $outMount = $outDir + ":/accept-out"

  function Invoke-Candidate {
    param([string]$Name, [string[]]$PyArgs, [string[]]$Mounts,
          [string]$Image = $CandidateImage)
    $runArgs = @("run", "--rm", "--network", $Network,
                 "--env-file", $candCred,
                 "--entrypoint", "python")
    if ($Mounts) {
      foreach ($m in $Mounts) { $runArgs += @("-v", $m) }
    }
    $runArgs += @($Image) + $PyArgs
    return Invoke-Native $Name "docker" $runArgs
  }

  # Identity: every connection the candidate/migration/tests use
  # must land on this run's isolated test DB, proven by connecting.
  foreach ($key in @("DATABASE_URL", "MIGRATION_DATABASE_URL",
                     "TEST_DATABASE_URL", "R411_TEST_PG_URL")) {
    $r = Invoke-Candidate ("identity " + $key) @(
      "/accept/identity.py", $key, $TestDb) @($helperMount)
    Assert-True ($r.StdOut.Trim() -eq $TestDb) `
      ($key + " current_database is exactly the isolated test db")
  }
  [void](Invoke-Candidate "image source matches manifest" @(
    "/accept/verify_manifest.py", "/accept-manifest.txt", "image") `
    @($helperMount, $manifestMount))

  # ---- migration on the isolated test DB only ----
  [void](Invoke-Candidate "alembic upgrade 0012 then head" @(
    "-m", "alembic", "upgrade", "0012_quant2_d01") $null)
  [void](Invoke-Candidate "alembic upgrade head" @(
    "-m", "alembic", "upgrade", "head") $null)
  $heads = Invoke-Candidate "alembic heads" @(
    "-m", "alembic", "heads") $null
  $headLines = @($heads.StdOut -split "`r?`n" |
    Where-Object { $_ -match '^\d{4}_' })
  Assert-True ($headLines.Count -eq 1) "alembic exactly one head"
  Assert-True ($headLines[0] -match [regex]::Escape($ExpectedHead)) `
    "alembic head is expected 0015"
  $current = Invoke-Candidate "alembic current" @(
    "-m", "alembic", "current") $null
  Assert-True ($current.StdOut -match [regex]::Escape($ExpectedHead)) `
    "alembic current is 0015 in isolated db"
  [void](Invoke-Candidate "alembic check" @(
    "-m", "alembic", "check") $null)
  $predCols = Iso-Sql $TestDb ("select string_agg(a.attname,',' " +
    "order by k.ord) from pg_constraint c join unnest(c.conkey) " +
    "with ordinality k(attnum,ord) on true join pg_attribute a " +
    "on a.attrelid=c.conrelid and a.attnum=k.attnum where " +
    "c.conname='uq_q2_cal_snap_predecessor' and c.contype='u'")
  Assert-True ($predCols -eq "predecessor_key") `
    "predecessor_key unique constraint exists"
  $verCols = Iso-Sql $TestDb ("select string_agg(a.attname,',' " +
    "order by k.ord) from pg_constraint c join unnest(c.conkey) " +
    "with ordinality k(attnum,ord) on true join pg_attribute a " +
    "on a.attrelid=c.conrelid and a.attnum=k.attnum where " +
    "c.conname='uq_q2_trading_calendar_version' and c.contype='u'")
  Assert-True ($verCols -eq ("source,market,source_record_id,version," +
    "available_at,raw_payload_hash,authority_level," +
    "verification_status")) `
    "calendar version unique constraint fields exact"
  [void](Invoke-Candidate "alembic downgrade 0012" @(
    "-m", "alembic", "downgrade", "0012_quant2_d01") $null)
  [void](Invoke-Candidate "alembic re-upgrade head" @(
    "-m", "alembic", "upgrade", "head") $null)
  [void](Invoke-Candidate "alembic check after roundtrip" @(
    "-m", "alembic", "check") $null)

  # ---- consistent-snapshot backup of the business DB ----
  # One REPEATABLE READ read-only transaction exports its snapshot;
  # pg_dump --snapshot dumps exactly that snapshot, and every
  # reconciliation value below is read inside the same transaction.
  # No before/after count interval is used anywhere.
  $coverTables = @("users", "quant2_funds", "quant2_fund_nav",
    "quant2_fund_holdings", "quant2_news_items",
    "quant2_news_entity_links", "quant2_trading_calendar",
    "quant2_calendar_snapshots", "quant2_calendar_announcements",
    "alembic_version")
  $schemaSql = "select md5(string_agg(table_name || '.' || " +
    "column_name || ':' || data_type || ':' || " +
    "coalesce(character_maximum_length::text,'') || ':' || " +
    "is_nullable, ',' order by table_name, ordinal_position)) " +
    "from information_schema.columns where table_schema='public'"
  # Structured constraint records, deterministically ordered:
  # schema, owner kind (table/domain), owner schema, owner name,
  # constraint name, type, validated, deferrable, deferred, and
  # the hex-encoded definition. Reconciled by
  # constraint_reconcile.py, never by definition text alone.
  $constraintSql = "select n.nspname || chr(31) || " +
    "case when c.conrelid <> 0 then 'table' " +
    "when c.contypid <> 0 then 'domain' else 'other' end || " +
    "chr(31) || coalesce(rn.nspname, tn.nspname, '') || " +
    "chr(31) || coalesce(rc.relname, rt.typname, '') || " +
    "chr(31) || c.conname || chr(31) || c.contype::text || chr(31) || " +
    "c.convalidated::text || chr(31) || " +
    "c.condeferrable::text || chr(31) || c.condeferred::text || " +
    "chr(31) || encode(convert_to(pg_get_constraintdef(c.oid), " +
    "'UTF8'), 'hex') from pg_constraint c " +
    "join pg_namespace n on n.oid = c.connamespace " +
    "left join pg_class rc on rc.oid = c.conrelid " +
    "left join pg_namespace rn on rn.oid = rc.relnamespace " +
    "left join pg_type rt on rt.oid = c.contypid " +
    "left join pg_namespace tn on tn.oid = rt.typnamespace " +
    "where n.nspname = 'public' order by n.nspname, " +
    "coalesce(rn.nspname, tn.nspname, ''), " +
    "coalesce(rc.relname, rt.typname, ''), c.conname, c.contype"
  function Table-Digest-Sql($Table) {
    return ("select count(*)::text || '|' || coalesce(md5(" +
      "string_agg(md5(x::text), '' order by md5(x::text))), " +
      "'empty') from (select * from " + $Table + ") x")
  }
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = "docker"
  $psi.Arguments = (@("exec", "-i", $script:BizContainer, "psql",
    "-v", "ON_ERROR_STOP=1", "-U", $BusinessUser, "-d", $BusinessDb,
    "-At") | ForEach-Object { Quote-Arg $_ }) -join " "
  $psi.UseShellExecute = $false
  $psi.RedirectStandardInput = $true
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.CreateNoWindow = $true
  $snapProc = New-Object System.Diagnostics.Process
  $snapProc.StartInfo = $psi
  [void]$snapProc.Start()
  $snapErrTask = $snapProc.StandardError.ReadToEndAsync()
  $script:SnapSeq = 0
  function Snap-Query($Sql) {
    $script:SnapSeq += 1
    $marker = "R412P1_MARKER_" + $script:SnapSeq
    $snapProc.StandardInput.WriteLine($Sql)
    $snapProc.StandardInput.WriteLine("SELECT '" + $marker + "';")
    $snapProc.StandardInput.Flush()
    $lines = @()
    while ($true) {
      $task = $snapProc.StandardOutput.ReadLineAsync()
      if (-not $task.Wait(180000)) {
        throw "snapshot session query timed out"
      }
      $line = $task.Result
      if ($null -eq $line) { throw "snapshot session closed early" }
      if ($line.Trim() -eq $marker) { break }
      $lines += $line
    }
    return $lines
  }
  # PowerShell unrolls a single-row Snap-Query result to a bare
  # string, so (Snap-Query ...)[0] would index the first
  # CHARACTER. Snap-Scalar collects explicitly with @(),
  # asserts exactly one row, and converts to a trimmed string.
  function Snap-Scalar($Sql, $Name) {
    $rows = @(Snap-Query $Sql)
    Assert-True ($rows.Count -eq 1) `
      ("snapshot scalar single row: " + $Name)
    return ([string]$rows[0]).Trim()
  }
  $backupName = "backup-r412p1-" + $RunId + ".dump"
  $script:BizTmpFiles = @("/tmp/" + $backupName)
  $backupFile = Join-Path $ControlDir $backupName
  try {
    [void](Snap-Query ("BEGIN TRANSACTION ISOLATION LEVEL " +
      "REPEATABLE READ READ ONLY;"))
    # Fixed query environment for every snapshot read below; the
    # restore side runs with the identical search_path.
    [void](Snap-Query ("SET LOCAL search_path = public, " +
      "pg_catalog;"))
    $snapId = Snap-Scalar "SELECT pg_export_snapshot();" `
      "snapshot id"
    Assert-True ($snapId -match '^[0-9A-Fa-f-]+$') `
      "exported a consistent snapshot id"
    Log-Line ("snapshot_id=" + $snapId)
    [void](Invoke-Native "pg_dump same snapshot (read-only)" "docker" @(
      "exec", $script:BizContainer, "pg_dump", "-U", $BusinessUser,
      "-d", $BusinessDb, "-Fc", ("--snapshot=" + $snapId),
      "-f", ("/tmp/" + $backupName)))
    [void](Invoke-Native "copy backup to controlled dir" "docker" @(
      "cp", ($script:BizContainer + ":/tmp/" + $backupName),
      $backupFile))
    $present = @(Snap-Query ("select table_name from " +
      "information_schema.tables where table_schema='public' " +
      "order by table_name;") | ForEach-Object { $_.Trim() })
    $snapValues = @{}
    foreach ($t in $coverTables) {
      if ($present -contains $t) {
        $snapValues[$t] = Snap-Scalar ((Table-Digest-Sql $t) +
          ";") ("table digest " + $t)
      } else {
        $snapValues[$t] = $null
        Log-Line ("table_not_present table=" + $t)
      }
    }
    $snapSchema = Snap-Scalar ($schemaSql + ";") "schema digest"
    # Constraint records from the SAME snapshot transaction that
    # exported the backup; reconciled after restore.
    $snapConstraintRows = @(Snap-Query ($constraintSql + ";") |
      Where-Object { $_ -ne "" })
    Assert-True ($snapConstraintRows.Count -gt 0) `
      "snapshot constraint records captured"
    $bizConstraintFile = Join-Path $outDir `
      "constraints-business.txt"
    Set-Content -Path $bizConstraintFile -Encoding UTF8 `
      -Value $snapConstraintRows
    Log-Line ("snapshot_constraint_count=" +
      $snapConstraintRows.Count)
    $snapAlembic = $null
    if ($present -contains "alembic_version") {
      $snapAlembic = Snap-Scalar ("select version_num from " +
        "alembic_version;") "alembic version"
    }
    [void](Snap-Query "ROLLBACK;")
  } finally {
    try {
      $snapProc.StandardInput.WriteLine("\q")
      $snapProc.StandardInput.Close()
    } catch { }
    if (-not $snapProc.WaitForExit(30000)) {
      $snapProc.Kill()
      throw "snapshot session did not exit"
    }
    $snapErr = $snapErrTask.Result
    if ($snapErr.Trim() -ne "") {
      Log-Line ("snapshot session stderr: " + $snapErr.Trim())
    }
    Assert-True ($snapProc.ExitCode -eq 0) `
      "snapshot session exited cleanly"
  }
  $backupItem = Get-Item $backupFile
  Assert-True ($backupItem.Length -gt 0) "backup file non-empty"
  $backupHash = (Get-FileHash $backupFile `
    -Algorithm SHA256).Hash.ToLower()
  Log-Line ("backup_bytes=" + $backupItem.Length +
    " backup_sha256=" + $backupHash + " backup_path=" + $backupFile)
  $script:RetainedBackup = $backupFile

  # Restore only into the isolated instance; reconcile exactly
  # against the same-snapshot values captured above.
  [void](Invoke-Native "copy backup into isolated postgres" "docker" @(
    "cp", $backupFile, ($PgContainer + ":/tmp/" + $backupName)))
  $list = Invoke-Native "pg_restore --list" "docker" @(
    "exec", $PgContainer, "pg_restore", "--list",
    ("/tmp/" + $backupName))
  Assert-True ($list.StdOut -match 'TABLE') `
    "pg_restore --list contains TABLE entries"
  [void](Invoke-Native "restore into isolated restore db" "docker" @(
    "exec", $PgContainer, "pg_restore", "-U", "accept_admin",
    "-d", $RestoreDb, "--no-owner", "--exit-on-error",
    ("/tmp/" + $backupName)))
  foreach ($t in $coverTables) {
    if ($null -eq $snapValues[$t]) {
      $rc = Iso-Sql $RestoreDb ("select count(*) from " +
        "information_schema.tables where table_schema='public' " +
        "and table_name='" + $t + "'")
      Assert-True ($rc -eq "0") `
        ("table absent in snapshot and restore: " + $t)
    } else {
      $restored = Iso-Sql $RestoreDb (Table-Digest-Sql $t)
      Assert-True ($restored -eq $snapValues[$t]) `
        ("same-snapshot count+digest exact table=" + $t)
    }
  }
  Assert-True ((Iso-Sql $RestoreDb $schemaSql) -eq $snapSchema) `
    "same-snapshot schema digest exact"
  # Restore-side constraint records under the identical fixed
  # search_path, then structured reconciliation in the candidate
  # image. Raw and normalized digests, counts, the equivalent
  # list, and true mismatch details are printed by the helper;
  # any true mismatch exits nonzero and stops acceptance.
  $restoreConstraintResult = Invoke-Native `
    "restore constraint records (fixed search_path)" "docker" @(
    "exec", "-e", "PGOPTIONS=-c search_path=public,pg_catalog",
    $PgContainer, "psql", "-v", "ON_ERROR_STOP=1",
    "-U", "accept_admin", "-d", $RestoreDb, "-tAc", $constraintSql)
  $restoreConstraintRows = @($restoreConstraintResult.StdOut `
    -split "`r?`n" | Where-Object { $_ -ne "" })
  Assert-True ($restoreConstraintRows.Count -gt 0) `
    "restore constraint records captured"
  $restoreConstraintFile = Join-Path $outDir `
    "constraints-restore.txt"
  Set-Content -Path $restoreConstraintFile -Encoding UTF8 `
    -Value $restoreConstraintRows
  $constraintReconcile = Invoke-Candidate `
    "structured constraint reconciliation" @(
    "/accept/constraint_reconcile.py",
    "/accept-out/constraints-business.txt",
    "/accept-out/constraints-restore.txt") `
    @($helperMount, $outMount)
  Assert-True ($constraintReconcile.StdOut -match `
    "CONSTRAINT_RECONCILE_PASS") `
    "same-snapshot constraint definitions exact"
  if ($snapAlembic) {
    Assert-True ((Iso-Sql $RestoreDb `
      "select version_num from alembic_version") -eq $snapAlembic) `
      "same-snapshot alembic version exact"
  }

  # ---- required PG/authority tests, JUnit-verified ----
  $testCtx = Join-Path $ControlDir "testctx"
  New-Item -ItemType Directory -Force -Path $testCtx | Out-Null
  Set-Content -Path (Join-Path $testCtx "Dockerfile") -Encoding ASCII `
    -Value @(
      ("FROM " + $CandidateImage),
      "RUN pip install --no-cache-dir pytest==9.0.2 httpx==0.28.1")
  [void](Invoke-Native "build test image (minimal context)" "docker" @(
    "build", "-t", $TestImage, $testCtx))
  [void](Invoke-Candidate "pytest present in test image" @(
    "-m", "pytest", "--version") $null $TestImage)
  [void](Invoke-Candidate "mounted tests match manifest" @(
    "/accept/verify_manifest.py", "/accept-manifest.txt", "tests") `
    @($helperMount, $manifestMount, $testsMount) $TestImage)
  $pytestArgs = @("-m", "pytest") + $script:RequiredNodes + @(
    "-q", "-p", "no:cacheprovider",
    "--junitxml=/accept-out/junit.xml")
  [void](Invoke-Candidate "required PG concurrency/authority tests" `
    $pytestArgs @($testsMount, $outMount) $TestImage)
  [void](Invoke-Candidate "junit required nodes all passed" @(
    "/accept/check_junit.py", "/accept-out/junit.xml",
    "/accept/required_nodes.txt") `
    @($helperMount, $outMount) $TestImage)
  Log-Line "ASSERT PASS: all required nodes executed and passed (JUnit)"

  $idle = Iso-Sql "postgres" ("select count(*) from " +
    "pg_stat_activity where state='idle in transaction' " +
    "and pid <> pg_backend_pid()")
  Assert-True ($idle -eq "0") `
    "no idle in transaction on isolated instance"
  $bizIdle = Biz-Sql $BusinessDb $BusinessUser ("select count(*) " +
    "from pg_stat_activity where state='idle in transaction' " +
    "and datname='" + $BusinessDb + "'")
  Log-Line ("business_idle_in_transaction_observed=" + $bizIdle)
  $script:MainOk = $true
}
catch {
  $script:Failure = Protect-Text $_.Exception.Message
  Log-Line ("ACCEPTANCE FAILED: " + $script:Failure)
}
finally {
  $cleanupErrors = @()
  if ($script:BizContainer -and $script:BizTmpFiles.Count -gt 0) {
    foreach ($f in $script:BizTmpFiles) {
      try {
        if ($f -notmatch ('^/tmp/backup-r412p1-' +
            '[A-Za-z0-9-]+\.dump$')) {
          $cleanupErrors += ("refusing unrecorded tmp path " + $f)
          continue
        }
        [void](Invoke-Native "remove business tmp backup" "docker" `
          @("exec", $script:BizContainer, "rm", "-f", "--", $f))
        $chk = Invoke-Native "verify business tmp backup gone" `
          "docker" @("exec", $script:BizContainer, "test",
            "!", "-e", $f) -AllowExit @(0, 1)
        if ($chk.ExitCode -ne 0) {
          $cleanupErrors += ("business tmp backup remains " + $f)
        } else {
          Log-Line ("cleanup business tmp backup removed " + $f)
        }
      } catch {
        $cleanupErrors += ("business tmp cleanup failed: " +
          (Protect-Text $_.Exception.Message))
      }
    }
  }
  if ($script:RetainedBackup) {
    if (Test-Path $script:RetainedBackup) {
      Log-Line ("retained controlled backup kept " +
        $script:RetainedBackup)
    } else {
      $cleanupErrors += "retained controlled backup missing"
    }
  }
  if ($script:PgStarted) {
    try {
      $r = Invoke-Native "remove isolated postgres container" "docker" `
        @("rm", "-f", "-v", $PgContainer) -AllowExit @(0, 1)
      $chk = Invoke-Native "verify isolated container gone" "docker" `
        @("inspect", $PgContainer) -AllowExit @(0, 1)
      if ($chk.ExitCode -eq 0) {
        $cleanupErrors += "isolated container still exists"
      } else {
        Log-Line "cleanup isolated container removed"
      }
      foreach ($v in $script:PgVolumes) {
        $vchk = Invoke-Native "verify isolated volume gone" "docker" `
          @("volume", "inspect", $v) -AllowExit @(0, 1)
        if ($vchk.ExitCode -eq 0) {
          $cleanupErrors += ("isolated volume remains " + $v)
        } else {
          Log-Line ("cleanup isolated volume removed " + $v)
        }
      }
      foreach ($v in $script:BizVolumes) {
        $vchk = Invoke-Native "verify business volume kept" "docker" `
          @("volume", "inspect", $v) -AllowExit @(0, 1)
        if ($vchk.ExitCode -ne 0) {
          $cleanupErrors += ("business volume missing " + $v)
        }
      }
    } catch {
      $cleanupErrors += ("container cleanup failed: " +
        (Protect-Text $_.Exception.Message))
    }
  }
  if ($script:NetworkCreated) {
    try {
      $r = Invoke-Native "remove acceptance network" "docker" `
        @("network", "rm", $Network) -AllowExit @(0, 1)
      $chk = Invoke-Native "verify network gone" "docker" `
        @("network", "inspect", $Network) -AllowExit @(0, 1)
      if ($chk.ExitCode -eq 0) {
        $cleanupErrors += "acceptance network still exists"
      } else {
        Log-Line "cleanup acceptance network removed"
      }
    } catch {
      $cleanupErrors += ("network cleanup failed: " +
        (Protect-Text $_.Exception.Message))
    }
  }
  foreach ($f in $script:CredFiles) {
    if (Test-Path $f) {
      try {
        Remove-Item $f -Force
        if (Test-Path $f) {
          $cleanupErrors += ("credential file still exists " + $f)
        } else {
          Log-Line ("cleanup credential file removed " +
            [IO.Path]::GetFileName($f))
        }
      } catch {
        $cleanupErrors += ("credential cleanup failed " + $f)
      }
    }
  }
  if ($cleanupErrors.Count -eq 0) {
    $script:CleanupOk = $true
    Log-Line ("ASSERT PASS: isolated container and volumes, " +
      "network, business tmp backup, and credential files " +
      "cleaned; business volumes and retained backup kept")
  } else {
    foreach ($e in $cleanupErrors) {
      Log-Line ("CLEANUP FAILED: " + $e)
    }
  }
}
if ($script:MainOk -and $script:CleanupOk) {
  Log-Line "DOCKER_POSTGRESQL_ACCEPTANCE_PASS"
  Log-Line ("log=" + $Log)
  exit 0
}
Log-Line "DOCKER_POSTGRESQL_ACCEPTANCE_FAIL"
Log-Line ("log=" + $Log)
exit 1
