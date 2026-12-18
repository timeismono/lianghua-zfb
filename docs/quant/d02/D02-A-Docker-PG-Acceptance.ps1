# D02-A / D02-A-R1 Docker PostgreSQL acceptance (owner PC, PS 5.1)
# DOCKER_POSTGRESQL_GATE=BLOCKED / NOT_RUN until run on the owner PC
# and the log is returned. Embedded pgserver does NOT substitute:
# the test image deliberately does not install pgserver, so an
# embedded-PostgreSQL fallback cannot run here at all.
#
# Based on the owner-PC-proven D01.2-R4.1.2-P1 acceptance mechanisms
# (async stdout/stderr capture, manifest SHA256 reconciliation,
# minimal build contexts, ACL-first credential files, JUnit node
# verification, per-resource cleanup verification).
#
# Safety contract:
# - Business database: never connected, migrated, stopped, or
#   deleted. This script does not even read the project .env.
#   Everything runs against one isolated temporary PostgreSQL
#   container on one isolated network, random per-run password.
# - Every candidate container run overrides --entrypoint explicitly;
#   the application never auto-starts or auto-migrates anything.
# - Build contexts are minimal copies in a controlled directory
#   OUTSIDE the Git work tree; the project directory (with .env)
#   is never a build context.
# - Passwords never appear in argv or logs. Credential files get an
#   ACL restricted to the current user BEFORE content is written,
#   and are deleted in finally with absence verified.
# - stdout/stderr are captured asynchronously on separate streams
#   (no sequential-read deadlock); only the exit code decides.
#   Log output never enters the pipeline.
# - Assertions, not printed SQL. Any failure stops the flow. The
#   final PASS marker prints only after the main flow AND every
#   cleanup step (exit code + resource absence) succeed.
#
# Test interface contract (backend/tests/test_quant2_d02a_*.py):
# - D02A_PG_TEST_URL: SQLAlchemy URL of an EMPTY database on this
#   run's isolated Docker PostgreSQL (separate from the migration
#   database). PG tests must use it when set and must FAIL, never
#   skip, when D02A_DOCKER_ACCEPTANCE=1 but the URL is missing or
#   unreachable. Tests migrate that database themselves (alembic
#   upgrade head) or create schema, use unique fund codes or clean
#   their own rows, and must not import pgserver at module level.
# - Required nodes are the fixed list below; no parametrization on
#   required nodes (JUnit name must equal the function name).
param(
  [string]$ProjectDir = (Join-Path $env:USERPROFILE "lianghua-s023-review"),
  [string]$PgImage = "postgres:16",
  [string]$ExpectedHead = "",
  [switch]$PreflightOnly
)
$ErrorActionPreference = "Stop"
$ProjectDir = $ProjectDir.TrimEnd('\')

$Stamp = Get-Date -Format "yyyyMMddHHmmss"
$Rand = Get-Random -Minimum 100000 -Maximum 999999
$RunId = $Stamp + "-" + $Rand
$ControlRoot = Join-Path $env:LOCALAPPDATA "lianghua-d02a"
$ControlDir = Join-Path $ControlRoot $RunId
$Log = Join-Path $ControlDir "acceptance.log"
$TestDb = "d02a_accept_" + $Rand
$PgTestDb = $TestDb + "_tests"
$PgContainer = "d02a-pg-" + $RunId
$Network = "d02a-net-" + $RunId
$CandidateImage = "lianghua-d02a-candidate:" + $RunId
$TestImage = "lianghua-d02a-candidate-test:" + $RunId
$DowngradeTarget = "0015_quant2_d012_r411"
$script:IsoSecret = ""
$script:CredFiles = @()
$script:DockerOk = $false
$script:PgStarted = $false
$script:NetworkCreated = $false
$script:CandidateBuilt = $false
$script:TestBuilt = $false
$script:PgVolumes = @()
$script:BuildCtx = ""
$script:TestCtx = ""
$script:MainOk = $false
$script:CleanupOk = $false
$script:Failure = ""
$script:ManifestFile = ""
$script:ManifestHash = ""
$script:JunitFile = ""

New-Item -ItemType Directory -Force -Path $ControlDir | Out-Null

function Protect-Text($Text) {
  $t = [string]$Text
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
# strictly separate. Both streams are drained asynchronously BEFORE
# waiting, so a child filling one pipe cannot deadlock the parent.
# Returns ONLY the result object. Normal stderr output (docker
# build progress, alembic logging) is logged, never treated as
# failure; the exit code alone decides.
function Invoke-Native {
  param(
    [string]$Name,
    [string]$FilePath,
    [string[]]$Arguments,
    [int[]]$AllowExit = @(0),
    [int]$TimeoutSec = 1800,
    [switch]$Quiet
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
  if (-not $proc.WaitForExit($TimeoutSec * 1000)) {
    try { $proc.Kill() } catch { }
    throw ("STEP TIMED OUT after " + $TimeoutSec + "s: " + $Name)
  }
  $stdout = $outTask.Result
  $stderr = $errTask.Result
  $code = $proc.ExitCode
  if (-not $Quiet) {
    foreach ($line in ($stdout -split "`r?`n")) {
      if ($line -ne "") { Log-Line ("stdout: " + $line) }
    }
    foreach ($line in ($stderr -split "`r?`n")) {
      if ($line -ne "") { Log-Line ("stderr: " + $line) }
    }
  }
  Log-Line ("exit=" + $code + " step=" + $Name)
  if ($AllowExit -notcontains $code) {
    throw ("STEP FAILED: " + $Name + " exit=" + $code)
  }
  return [pscustomobject]@{
    StdOut = $stdout; StdErr = $stderr; ExitCode = $code }
}
# SQL on the ISOLATED instance only, via its own container socket.
function Iso-Sql($Db, $Sql) {
  if ($Db -notmatch '^[A-Za-z0-9_]+$') { throw "unsafe db name" }
  $r = Invoke-Native ("iso sql db=" + $Db) "docker" @(
    "exec", $PgContainer, "psql", "-v", "ON_ERROR_STOP=1",
    "-U", "accept_admin", "-d", $Db, "-tAc", $Sql)
  return $r.StdOut.Trim()
}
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
problems = []
for case in root.iter("testcase"):
    classname = case.get("classname", "")
    name = case.get("name", "")
    module = classname.replace(".", "/") + ".py"
    node = module + "::" + name
    status = "passed"
    for child in case:
        if child.tag in ("failure", "error", "skipped"):
            status = child.tag
    if node in seen:
        problems.append(node + " DUPLICATE")
    seen[node] = status
for node in expected:
    if node not in seen:
        problems.append(node + " NOT_EXECUTED")
    elif seen[node] != "passed":
        problems.append(node + " " + seen[node].upper())
for node in seen:
    if node not in expected:
        problems.append(node + " UNEXPECTED")
print("expected", len(expected), "seen", len(seen),
      "problems", problems)
sys.exit(1 if problems else 0)
'@
Set-Content -Path (Join-Path $script:HelperDir "check_junit.py") `
  -Encoding ASCII -Value $checkJunitPy

# Fixed required test nodes: every test in the D02-A foundation
# file plus the D02-A-R1 PostgreSQL nodes and D02-A-R1.1 boundary
# nodes (27 required; JUnit expected must equal seen). Verified from the JUnit
# XML exported to the controlled host directory; a missing,
# skipped, duplicated, or failed node never passes.
$script:RequiredNodes = @(
  "tests/test_quant2_d02a_foundation.py::test_profile_scd_close_open_and_pit",
  "tests/test_quant2_d02a_foundation.py::test_profile_same_day_repeat_and_conflict_quarantine",
  "tests/test_quant2_d02a_foundation.py::test_profile_observed_backfill_rejected_and_rollback",
  "tests/test_quant2_d02a_foundation.py::test_lifecycle_liquidated_retained_and_survivorship",
  "tests/test_quant2_d02a_foundation.py::test_canonicalize_categories",
  "tests/test_quant2_d02a_foundation.py::test_enrich_idempotent",
  "tests/test_quant2_d02a_foundation.py::test_nav_revision_pit_case_c_and_assumed_separation",
  "tests/test_quant2_d02a_foundation.py::test_nav_same_payload_dedup_case_h_and_d_level",
  "tests/test_quant2_d02a_foundation.py::test_dividend_per10_conversion_and_total_return_vectors",
  "tests/test_quant2_d02a_foundation.py::test_fee_parse_and_quarantine",
  "tests/test_quant2_d02a_foundation.py::test_coverage_distinguishes_and_dedupes_share_classes",
  "tests/test_quant2_d02a_foundation.py::test_foundation_api_default_off_404",
  "tests/test_quant2_d02a_foundation.py::test_pg_exclusion_partial_unique_concurrency",
  "tests/test_quant2_d02a_r1.py::test_pg_r1_exclusion_constraint_real_type",
  "tests/test_quant2_d02a_r1.py::test_pg_r1_profile_overlap_rejected_by_database",
  "tests/test_quant2_d02a_r1.py::test_pg_r1_concurrent_change_single_current",
  "tests/test_quant2_d02a_r1.py::test_pg_r1_partial_unique_current_enforced",
  "tests/test_quant2_d02a_r11.py::test_r11_empty_db_unknown_never_total_return",
  "tests/test_quant2_d02a_r11.py::test_r11_verified_empty_real_no_dividend",
  "tests/test_quant2_d02a_r11.py::test_r11_partial_failed_unverified_window_not_total",
  "tests/test_quant2_d02a_r11.py::test_r11_evidence_fund_cutoff_expiry_and_tamper",
  "tests/test_quant2_d02a_r11.py::test_r11_coverage_conflict_dates_not_qualified",
  "tests/test_quant2_d02a_r11.py::test_r11_coverage_subject_counts_and_complete_history",
  "tests/test_quant2_d02a_r11.py::test_r11_same_unit_different_accumulated_conflicts",
  "tests/test_quant2_d02a_r11.py::test_r11_profile_cross_source_no_overwrite",
  "tests/test_quant2_d02a_r11.py::test_r11_fee_cross_source_conflict_quarantined",
  "tests/test_quant2_d02a_r11.py::test_r11_0017_downgrade_blocked_nonempty_history"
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
                     "backend/alembic.ini", "backend/pyproject.toml")) {
    $p = Join-Path $ProjectDir $rel
    Assert-True (Test-Path $p) ("manifest input exists " + $rel)
    $files += Get-Item $p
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
    "  acceptance/D02-A-Docker-PG-Acceptance.ps1")
  foreach ($helper in @("identity.py", "verify_manifest.py",
                        "check_junit.py", "required_nodes.txt")) {
    $hp = Join-Path $script:HelperDir $helper
    $hh = (Get-FileHash $hp -Algorithm SHA256).Hash.ToLower()
    $lines += ($hh + "  acceptance/" + $helper)
  }
  foreach ($must in @("backend/alembic/env.py",
                      "backend/tests/conftest.py",
                      "backend/tests/test_quant2_d02a_foundation.py",
                      "backend/tests/test_quant2_d02a_r1.py",
                      "backend/alembic/versions/0016_quant2_d02a_fund_foundation.py",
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
  [void](Invoke-Native ("restrict credential ACL " + $Name) "icacls" @(
    $path, "/inheritance:r", "/grant:r", ($env:USERNAME + ":F")))
  Set-Content -Path $path -Encoding ASCII -Value $Lines
  $script:CredFiles += $path
  return $path
}

try {
  Log-Line ("run_id=" + $RunId + " control_dir=" + $ControlDir)
  Assert-True (-not $ControlDir.StartsWith($ProjectDir,
    [System.StringComparison]::OrdinalIgnoreCase)) `
    "controlled dir is outside the Git work tree"
  Assert-ScriptSyntax
  Assert-True (Test-Path $ProjectDir) "project dir exists"
  foreach ($rel in @("backend/Dockerfile", "backend/requirements.txt",
                     "backend/requirements-dev.txt",
                     "backend/alembic.ini", "backend/pyproject.toml",
                     "backend/tests/conftest.py",
                     "backend/tests/test_quant2_d02a_foundation.py",
                     "backend/tests/test_quant2_d02a_r1.py",
                     "backend/alembic/versions/0015_quant2_d012_r411_authority_version_identity.py",
                     "backend/alembic/versions/0016_quant2_d02a_fund_foundation.py")) {
    Assert-True (Test-Path (Join-Path $ProjectDir $rel)) `
      ("project file exists " + $rel)
  }
  # Every required node must exist as a test function on the host,
  # and both D02-A test files must read the isolated-PG URL from
  # the environment (never silently fall back to embedded PG here).
  foreach ($node in $script:RequiredNodes) {
    $parts = $node -split "::", 2
    $testFile = Join-Path $ProjectDir ("backend/" + $parts[0])
    $hit = Select-String -LiteralPath $testFile -SimpleMatch `
      ("def " + $parts[1] + "(")
    Assert-True ($null -ne $hit) ("required node exists " + $node)
  }
  foreach ($rel in @("backend/tests/test_quant2_d02a_foundation.py",
                     "backend/tests/test_quant2_d02a_r1.py")) {
    $hit = Select-String -LiteralPath (Join-Path $ProjectDir $rel) `
      -SimpleMatch "D02A_PG_TEST_URL"
    Assert-True ($null -ne $hit) `
      ("test file reads D02A_PG_TEST_URL " + $rel)
  }
  $dockerVer = Invoke-Native "docker version" "docker" @(
    "version", "--format", "{{.Server.Version}}")
  $script:DockerOk = $true
  Log-Line ("docker_server_version=" + $dockerVer.StdOut.Trim())
  Build-Manifest

  if ($PreflightOnly) {
    Log-Line "PREFLIGHT ONLY: no container, network, image, or database created"
    Log-Line "D02A_DOCKER_POSTGRESQL_PREFLIGHT_PASS"
    Log-Line ("log=" + $Log)
    exit 0
  }

  # ---- candidate image (minimal context, never the project dir) ----
  $ctx = Join-Path $ControlDir "buildctx"
  $script:BuildCtx = $ctx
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
      ("d02a.manifest.sha256=" + $script:ManifestHash),
      "--label", ("d02a.run=" + $RunId),
      "-t", $CandidateImage, $ctx))
  $script:CandidateBuilt = $true
  $imgJson = (Invoke-Native "inspect candidate image" "docker" @(
    "image", "inspect", $CandidateImage)).StdOut
  $img = ($imgJson | ConvertFrom-Json)[0]
  Log-Line ("image_entrypoint=" + ($img.Config.Entrypoint -join " "))
  Log-Line ("image_cmd=" + ($img.Config.Cmd -join " "))
  Log-Line ("image_workdir=" + $img.Config.WorkingDir)
  Assert-True ($img.Config.Labels.'d02a.manifest.sha256' -eq `
    $script:ManifestHash) "image manifest label matches host manifest"

  # ---- test image: candidate + dev test dependencies ----
  # backend/Dockerfile copies neither tests nor pytest, so tests
  # run in this separate image with the real tests directory
  # mounted read-only. pgserver is deliberately NOT installed:
  # embedded PostgreSQL must not substitute for Docker PostgreSQL,
  # and a fallback attempt fails instead of silently passing.
  # Versions mirror backend/requirements-dev.txt.
  $testCtx = Join-Path $ControlDir "testctx"
  $script:TestCtx = $testCtx
  New-Item -ItemType Directory -Force -Path $testCtx | Out-Null
  Set-Content -Path (Join-Path $testCtx "Dockerfile") -Encoding ASCII `
    -Value @(
      ("FROM " + $CandidateImage),
      "RUN pip install --no-cache-dir pytest==9.0.2 httpx==0.28.1 pandas==2.3.3")
  [void](Invoke-Native "build test image (minimal context)" "docker" @(
    "build", "--label", ("d02a.run=" + $RunId),
    "-t", $TestImage, $testCtx))
  $script:TestBuilt = $true

  # ---- isolated network + isolated PostgreSQL instance ----
  $script:IsoSecret = ([guid]::NewGuid().ToString("N") +
    [guid]::NewGuid().ToString("N"))
  $pgCred = New-CredentialFile "pg-cred.env" @(
    "POSTGRES_USER=accept_admin",
    ("POSTGRES_PASSWORD=" + $script:IsoSecret),
    "POSTGRES_DB=postgres")
  [void](Invoke-Native "create isolated acceptance network" "docker" @(
    "network", "create", "--label", ("d02a.run=" + $RunId), $Network))
  $script:NetworkCreated = $true
  [void](Invoke-Native "start isolated postgres" "docker" @(
    "run", "-d", "--name", $PgContainer, "--network", $Network,
    "--label", ("d02a.run=" + $RunId),
    "--env-file", $pgCred, $PgImage))
  $script:PgStarted = $true
  $script:PgVolumes = @(Volume-Names $PgContainer)
  Log-Line ("isolated_volumes=" + ($script:PgVolumes -join ","))
  $ready = $false
  for ($i = 0; $i -lt 60; $i++) {
    $r = Invoke-Native "wait isolated postgres ready" "docker" @(
      "exec", $PgContainer, "pg_isready", "-U", "accept_admin") `
      -AllowExit @(0, 1, 2) -TimeoutSec 30 -Quiet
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
  $pgVersion = Iso-Sql "postgres" "show server_version"
  Log-Line ("isolated_postgres_version=" + $pgVersion)
  Assert-True ($pgVersion -match '^1[5-9]\.') `
    "isolated postgres major version >= 15"
  [void](Iso-Sql "postgres" ("CREATE DATABASE " + $TestDb))
  [void](Iso-Sql "postgres" ("CREATE DATABASE " + $PgTestDb))
  Log-Line ("isolated_migration_db=" + $TestDb +
    " isolated_pg_test_db=" + $PgTestDb)

  # Candidate credentials: isolated instance only, random password,
  # never in argv. Migration runs see the migration database; the
  # pytest run sees only the empty PG-test database.
  $migUrl = "postgresql+psycopg://accept_admin:" + $script:IsoSecret +
    "@" + $PgContainer + ":5432/" + $TestDb
  $pgTestUrl = "postgresql+psycopg://accept_admin:" +
    $script:IsoSecret + "@" + $PgContainer + ":5432/" + $PgTestDb
  $migCred = New-CredentialFile "migration-cred.env" @(
    ("DATABASE_URL=" + $migUrl),
    ("D02A_PG_TEST_URL=" + $pgTestUrl),
    "D02A_DOCKER_ACCEPTANCE=1")
  $testCred = New-CredentialFile "test-cred.env" @(
    ("DATABASE_URL=" + $pgTestUrl),
    ("TEST_DATABASE_URL=" + $pgTestUrl),
    ("D02A_PG_TEST_URL=" + $pgTestUrl),
    "D02A_DOCKER_ACCEPTANCE=1")
  $helperMount = $script:HelperDir + ":/accept:ro"
  $manifestMount = $script:ManifestFile + ":/accept-manifest.txt:ro"
  $testsMount = (Join-Path $ProjectDir "backend/tests") + ":/app/tests:ro"
  $outDir = Join-Path $ControlDir "out"
  New-Item -ItemType Directory -Force -Path $outDir | Out-Null
  $outMount = $outDir + ":/accept-out"
  $script:JunitFile = Join-Path $outDir "junit.xml"

  function Invoke-Candidate {
    param([string]$Name, [string[]]$PyArgs, [string[]]$Mounts,
          [string]$Image = $CandidateImage,
          [string]$CredFile = $migCred)
    $runArgs = @("run", "--rm", "--network", $Network,
                 "--label", ("d02a.run=" + $RunId),
                 "--env-file", $CredFile,
                 "--entrypoint", "python")
    if ($Mounts) {
      foreach ($m in $Mounts) { $runArgs += @("-v", $m) }
    }
    $runArgs += @($Image) + $PyArgs
    return Invoke-Native $Name "docker" $runArgs
  }

  # Identity: every connection candidate/migration/tests use must
  # land on this run's isolated databases, proven by connecting.
  $r = Invoke-Candidate "identity DATABASE_URL (migration)" @(
    "/accept/identity.py", "DATABASE_URL", $TestDb) @($helperMount)
  Assert-True ($r.StdOut.Trim() -eq $TestDb) `
    "migration DATABASE_URL is exactly the isolated migration db"
  $r = Invoke-Candidate "identity D02A_PG_TEST_URL" @(
    "/accept/identity.py", "D02A_PG_TEST_URL", $PgTestDb) `
    @($helperMount) $TestImage $testCred
  Assert-True ($r.StdOut.Trim() -eq $PgTestDb) `
    "D02A_PG_TEST_URL is exactly the isolated PG test db"
  [void](Invoke-Candidate "image source matches manifest" @(
    "/accept/verify_manifest.py", "/accept-manifest.txt", "image") `
    @($helperMount, $manifestMount))
  [void](Invoke-Candidate "pytest present in test image" @(
    "-m", "pytest", "--version") $null $TestImage $testCred)
  [void](Invoke-Candidate "mounted tests match manifest" @(
    "/accept/verify_manifest.py", "/accept-manifest.txt", "tests") `
    @($helperMount, $manifestMount, $testsMount) $TestImage $testCred)

  # ---- migration roundtrip on the isolated migration DB only ----
  # 0015 -> head -> 0015 -> head. Head is whatever single head the
  # candidate actually has (0016, or a later R1 revision such as
  # 0017); it must be strictly newer than 0015.
  $heads = Invoke-Candidate "alembic heads" @(
    "-m", "alembic", "heads") $null
  $headLines = @($heads.StdOut -split "`r?`n" |
    Where-Object { $_ -match '^\d{4}_' })
  Assert-True ($headLines.Count -eq 1) "alembic exactly one head"
  $Head = ($headLines[0] -split "\s+")[0]
  Log-Line ("alembic_head=" + $Head)
  Assert-True ($Head -match '^\d{4}_') "alembic head revision parsed"
  Assert-True ([int]$Head.Substring(0, 4) -ge 16) `
    "alembic head is 0016 or later"
  if ($ExpectedHead) {
    Assert-True ($Head -eq $ExpectedHead) `
      "alembic head equals ExpectedHead parameter"
  }
  [void](Invoke-Candidate "alembic upgrade 0015" @(
    "-m", "alembic", "upgrade", $DowngradeTarget) $null)
  $current = Invoke-Candidate "alembic current at 0015" @(
    "-m", "alembic", "current") $null
  Assert-True ($current.StdOut -match [regex]::Escape($DowngradeTarget)) `
    "alembic current is 0015 in isolated db"
  $d02Tables = "('quant2_fund_profile_versions'," +
    "'quant2_fund_profile_observations','quant2_fund_nav_versions'," +
    "'quant2_fund_dividends','quant2_fund_fee_tiers')"
  $n = Iso-Sql $TestDb ("select count(*) from " +
    "information_schema.tables where table_schema='public' " +
    "and table_name in " + $d02Tables)
  Assert-True ($n -eq "0") "no D02-A tables at 0015"
  [void](Invoke-Candidate "alembic upgrade head" @(
    "-m", "alembic", "upgrade", "head") $null)
  $current = Invoke-Candidate "alembic current at head" @(
    "-m", "alembic", "current") $null
  Assert-True ($current.StdOut -match [regex]::Escape($Head)) `
    "alembic current is head in isolated db"
  [void](Invoke-Candidate "alembic check at head" @(
    "-m", "alembic", "check") $null)
  [void](Invoke-Candidate "alembic downgrade 0015" @(
    "-m", "alembic", "downgrade", $DowngradeTarget) $null)
  $current = Invoke-Candidate "alembic current after downgrade" @(
    "-m", "alembic", "current") $null
  Assert-True ($current.StdOut -match [regex]::Escape($DowngradeTarget)) `
    "alembic current is 0015 after downgrade"
  $n = Iso-Sql $TestDb ("select count(*) from " +
    "information_schema.tables where table_schema='public' " +
    "and table_name in " + $d02Tables)
  Assert-True ($n -eq "0") "D02-A tables removed by downgrade to 0015"
  [void](Invoke-Candidate "alembic re-upgrade head" @(
    "-m", "alembic", "upgrade", "head") $null)
  $current = Invoke-Candidate "alembic current after roundtrip" @(
    "-m", "alembic", "current") $null
  Assert-True ($current.StdOut -match [regex]::Escape($Head)) `
    "alembic current is head after roundtrip"
  [void](Invoke-Candidate "alembic check after roundtrip" @(
    "-m", "alembic", "check") $null)

  # ---- real exclusion constraint at head (no trigger substitute) ----
  $n = Iso-Sql $TestDb ("select count(*) from " +
    "information_schema.tables where table_schema='public' " +
    "and table_name in " + $d02Tables)
  Assert-True ($n -eq "5") "five D02-A tables exist at head"
  $n = Iso-Sql $TestDb ("select count(*) from pg_constraint " +
    "where conname = 'ex_q2_profile_no_overlap'")
  Assert-True ($n -eq "1") `
    "exactly one ex_q2_profile_no_overlap constraint"
  $exRow = Iso-Sql $TestDb ("select c.contype::text || '|' || " +
    "rc.relname || '|' || pg_get_constraintdef(c.oid) " +
    "from pg_constraint c join pg_class rc on rc.oid = c.conrelid " +
    "where c.conname = 'ex_q2_profile_no_overlap'")
  Log-Line ("exclusion_constraint_row=" + $exRow)
  $exParts = $exRow -split "\|", 3
  Assert-True ($exParts.Count -eq 3) `
    "ex_q2_profile_no_overlap exists exactly once"
  Assert-True ($exParts[0] -eq "x") `
    "ex_q2_profile_no_overlap contype is x (exclusion)"
  Assert-True ($exParts[1] -eq "quant2_fund_profile_versions") `
    "exclusion constraint is on quant2_fund_profile_versions"
  Assert-True ($exParts[2] -match 'EXCLUDE USING gist') `
    "exclusion constraint definition uses EXCLUDE USING gist"
  $n = Iso-Sql $TestDb ("select count(*) from pg_trigger " +
    "where tgname = 'trg_q2_profile_no_overlap'")
  Assert-True ($n -eq "0") `
    "no trigger substitute for the exclusion constraint"
  $n = Iso-Sql $TestDb ("select count(*) from pg_extension " +
    "where extname = 'btree_gist'")
  Assert-True ($n -eq "1") "btree_gist extension installed"
  $idxDef = Iso-Sql $TestDb ("select indexdef from pg_indexes " +
    "where indexname = 'uq_q2_profile_current'")
  Log-Line ("partial_unique_indexdef=" + $idxDef)
  Assert-True ($idxDef -match 'UNIQUE INDEX') `
    "uq_q2_profile_current is a unique index"
  Assert-True ($idxDef -match 'valid_to IS NULL') `
    "uq_q2_profile_current is partial on valid_to IS NULL"

  # ---- required tests, JUnit exported to controlled host dir ----
  $pytestArgs = @("-m", "pytest") + $script:RequiredNodes + @(
    "-q", "-p", "no:cacheprovider",
    "--junitxml=/accept-out/junit.xml")
  [void](Invoke-Candidate "required D02-A/R1 tests" `
    $pytestArgs @($testsMount, $outMount) $TestImage $testCred)
  Assert-True (Test-Path $script:JunitFile) `
    "JUnit XML exported to controlled host directory"
  $junitItem = Get-Item $script:JunitFile
  Assert-True ($junitItem.Length -gt 0) "JUnit XML non-empty"
  $junitHash = (Get-FileHash $script:JunitFile `
    -Algorithm SHA256).Hash.ToLower()
  Log-Line ("junit_bytes=" + $junitItem.Length +
    " junit_sha256=" + $junitHash + " junit_path=" + $script:JunitFile)
  [void](Invoke-Candidate "junit required nodes all passed" @(
    "/accept/check_junit.py", "/accept-out/junit.xml",
    "/accept/required_nodes.txt") `
    @($helperMount, $outMount) $TestImage $testCred)
  # Host-side parse too: totals must be exact, zero skip/fail/error.
  [xml]$junitXml = Get-Content -LiteralPath $script:JunitFile -Raw
  $suites = @()
  if ($junitXml.testsuites) { $suites = @($junitXml.testsuites.testsuite) }
  elseif ($junitXml.testsuite) { $suites = @($junitXml.testsuite) }
  Assert-True ($suites.Count -ge 1) "JUnit XML has a testsuite"
  $totTests = 0; $totFail = 0; $totErr = 0; $totSkip = 0
  foreach ($s in $suites) {
    $totTests += [int]$s.tests
    $totFail += [int]$s.failures
    $totErr += [int]$s.errors
    $totSkip += [int]$s.skipped
  }
  Log-Line ("junit_totals tests=" + $totTests + " failures=" +
    $totFail + " errors=" + $totErr + " skipped=" + $totSkip)
  Assert-True ($totTests -eq $script:RequiredNodes.Count) `
    "JUnit test count equals required node count"
  Assert-True (($totFail + $totErr + $totSkip) -eq 0) `
    "JUnit has zero failures, errors, and skips"
  Log-Line "ASSERT PASS: all required nodes executed and passed (JUnit)"

  $idle = Iso-Sql "postgres" ("select count(*) from " +
    "pg_stat_activity where state = 'idle in transaction' " +
    "and pid <> pg_backend_pid()")
  Assert-True ($idle -eq "0") `
    "no idle in transaction on isolated instance"
  $script:MainOk = $true
}
catch {
  $script:Failure = Protect-Text $_.Exception.Message
  Log-Line ("ACCEPTANCE FAILED: " + $script:Failure)
}
finally {
  # Every cleanup step checks its exit code AND verifies the
  # resource is actually gone. A resource this run created must
  # remove with exit 0; absence is then proven by a failing
  # inspect. Any cleanup error blocks the PASS marker.
  $cleanupErrors = @()
  if ($script:DockerOk) {
    # Sweep any labelled candidate containers left behind (normal
    # runs are --rm; this covers a killed or timed-out run).
    try {
      $left = Invoke-Native "list labelled containers" "docker" @(
        "ps", "-a", "--filter", ("label=d02a.run=" + $RunId),
        "--format", "{{.Names}}") -AllowExit @(0, 1)
      if ($left.ExitCode -ne 0) {
        $cleanupErrors += "labelled container list failed"
      } else {
        foreach ($name in ($left.StdOut -split "`r?`n")) {
          $n = $name.Trim()
          if ($n -eq "" -or $n -eq $PgContainer) { continue }
          $rm = Invoke-Native ("remove leftover container " + $n) `
            "docker" @("rm", "-f", "-v", $n) -AllowExit @(0, 1)
          $chk = Invoke-Native ("verify container gone " + $n) `
            "docker" @("inspect", $n) -AllowExit @(0, 1)
          if ($rm.ExitCode -ne 0 -or $chk.ExitCode -eq 0) {
            $cleanupErrors += ("leftover container remains " + $n)
          } else {
            Log-Line ("cleanup leftover container removed " + $n)
          }
        }
      }
    } catch {
      $cleanupErrors += ("container sweep failed: " +
        (Protect-Text $_.Exception.Message))
    }
    if ($script:PgStarted) {
      try {
        $rm = Invoke-Native "remove isolated postgres container" `
          "docker" @("rm", "-f", "-v", $PgContainer) -AllowExit @(0, 1)
        if ($rm.ExitCode -ne 0) {
          $cleanupErrors += "isolated container removal exit nonzero"
        }
        $chk = Invoke-Native "verify isolated container gone" `
          "docker" @("inspect", $PgContainer) -AllowExit @(0, 1)
        if ($chk.ExitCode -eq 0) {
          $cleanupErrors += "isolated container still exists"
        } else {
          Log-Line "cleanup isolated container removed"
        }
        foreach ($v in $script:PgVolumes) {
          $vchk = Invoke-Native "verify isolated volume gone" `
            "docker" @("volume", "inspect", $v) -AllowExit @(0, 1)
          if ($vchk.ExitCode -eq 0) {
            $vrm = Invoke-Native "remove isolated volume" "docker" @(
              "volume", "rm", $v) -AllowExit @(0, 1)
            $vchk2 = Invoke-Native "re-verify isolated volume gone" `
              "docker" @("volume", "inspect", $v) -AllowExit @(0, 1)
            if ($vrm.ExitCode -ne 0 -or $vchk2.ExitCode -eq 0) {
              $cleanupErrors += ("isolated volume remains " + $v)
            } else {
              Log-Line ("cleanup isolated volume removed " + $v)
            }
          } else {
            Log-Line ("cleanup isolated volume removed " + $v)
          }
        }
      } catch {
        $cleanupErrors += ("container cleanup failed: " +
          (Protect-Text $_.Exception.Message))
      }
    }
    if ($script:NetworkCreated) {
      try {
        $rm = Invoke-Native "remove acceptance network" "docker" @(
          "network", "rm", $Network) -AllowExit @(0, 1)
        if ($rm.ExitCode -ne 0) {
          $cleanupErrors += "network removal exit nonzero"
        }
        $chk = Invoke-Native "verify network gone" "docker" @(
          "network", "inspect", $Network) -AllowExit @(0, 1)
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
    foreach ($imageName in @($TestImage, $CandidateImage)) {
      $built = $script:CandidateBuilt
      if ($imageName -eq $TestImage) { $built = $script:TestBuilt }
      if (-not $built) { continue }
      try {
        $rm = Invoke-Native ("remove image " + $imageName) "docker" @(
          "rmi", "-f", $imageName) -AllowExit @(0, 1)
        if ($rm.ExitCode -ne 0) {
          $cleanupErrors += ("image removal exit nonzero " + $imageName)
        }
        $chk = Invoke-Native ("verify image gone " + $imageName) `
          "docker" @("image", "inspect", $imageName) -AllowExit @(0, 1)
        if ($chk.ExitCode -eq 0) {
          $cleanupErrors += ("image still exists " + $imageName)
        } else {
          Log-Line ("cleanup image removed " + $imageName)
        }
      } catch {
        $cleanupErrors += ("image cleanup failed " + $imageName + ": " +
          (Protect-Text $_.Exception.Message))
      }
    }
  }
  foreach ($f in $script:CredFiles) {
    try {
      if (Test-Path $f) { Remove-Item $f -Force }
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
  foreach ($d in @($script:BuildCtx, $script:TestCtx)) {
    if (-not $d) { continue }
    try {
      if (Test-Path $d) { Remove-Item $d -Recurse -Force }
      if (Test-Path $d) {
        $cleanupErrors += ("build context still exists " + $d)
      } else {
        Log-Line ("cleanup build context removed " + $d)
      }
    } catch {
      $cleanupErrors += ("build context cleanup failed " + $d)
    }
  }
  if ($cleanupErrors.Count -eq 0) {
    $script:CleanupOk = $true
    Log-Line ("ASSERT PASS: isolated container and volumes, " +
      "network, images, credential files, and build contexts " +
      "cleaned and verified absent")
  } else {
    foreach ($e in $cleanupErrors) {
      Log-Line ("CLEANUP FAILED: " + $e)
    }
  }
}
if ($script:MainOk -and $script:CleanupOk) {
  Log-Line "D02A_DOCKER_POSTGRESQL_ACCEPTANCE_PASS"
  Log-Line ("log=" + $Log)
  Log-Line ("manifest=" + $script:ManifestFile +
    " manifest_sha256=" + $script:ManifestHash)
  Log-Line ("junit=" + $script:JunitFile)
  exit 0
}
Log-Line "D02A_DOCKER_POSTGRESQL_ACCEPTANCE_FAIL"
if ($script:Failure) { Log-Line ("failure=" + $script:Failure) }
Log-Line ("log=" + $Log)
exit 1
