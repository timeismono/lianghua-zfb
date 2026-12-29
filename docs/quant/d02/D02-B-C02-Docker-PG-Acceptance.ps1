# D02-B-C02 Docker PostgreSQL acceptance (owner PC, PS 5.1)
# Stage: D02-B-C02 + R1 + R1-P1 + R2a + R2a-R1 + R2a-R1-P1 + R2a-R1-P2 + R2a-R1-P2.1 + R2a-R1-P2.2 + W1 PS5.1 quoting fix + R5 fund policy + C05/C07/C08 audit fix + S10 system acceptance + C06 corp-action evidence + C09 coverage-expansion planning + C10 calendar evidence intake + C11 review separation + C12 SZSE intake/SSE blocked + C13 HKEX intake/stale-lock recovery + C12 SZSE official-URL admission prep + C14 announcement_audit formal-from-snapshot fix + C17 index cross-source lineage/compare + C18 terms check/lineage seed scope + C19 ETF cross-source lineage/compare + C20 commodity cross-source lineage/compare + C21 exchange-official commodity lineage/compare + C22 exchange seed scope/industry-stock probe + C23 shenwan-stock seed scope/L2-corpaction probe + C24 corp-nav-factor seed scope/NAV second-source probe + C25 NAV no-page one-attempt exhaust + C27 stock three-source summary + C28 ETF multi-subject summary + C29 NAV second-source compare/summary + C30 index multi-subject summary + C31 commodity multi-subject summary + C32 ETF tencent-sina summary + C33 NAV enqueue deferred order + C34 stock multi-subject summary + C35 dividend dual-view compare/summary + C36 parallel expansion merge + product-layer real-NAV descriptive analytics + usability round + on-demand single-fund viewing + audit regressions (473 prior + 18 product-nav nodes = 491 nodes)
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
# Test interface contract (backend/tests/test_quant2_d02b06_quality.py):
# - D02B06_PG_TEST_URL: SQLAlchemy URL of an EMPTY database on this
#   run's isolated Docker PostgreSQL (separate from the migration
#   database). PG tests must use it when set and must FAIL, never
#   skip, when D02B06_DOCKER_ACCEPTANCE=1 but the URL is missing or
#   unreachable. Tests migrate that database themselves (alembic
#   upgrade head) or create schema, use unique fund codes or clean
#   their own rows, and must not import pgserver at module level.
# - Required nodes are the fixed list below; no parametrization on
#   required nodes (JUnit name must equal the function name).
param(
  [string]$ProjectDir = (Join-Path $env:USERPROFILE "lianghua-s023-review"),
  [string]$PgImage = "postgres:16",
  [string]$ExpectedGitSha = "",
  [string]$ExpectedHead = "0032_quant2_c09_cov",
  [string]$ExpectedScriptSha256 = "",
  [switch]$PreflightOnly
)
$ErrorActionPreference = "Stop"
# Encoding pair: the W1 entry parent decodes this child's
# captured bytes as UTF-8 and parses the log path, which
# sits under a Chinese-plus-space user profile. Set the
# console output encoding to UTF-8 before any output so
# that path survives the pipe instead of legacy-code-page
# mojibake failing the entry log check closed.
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$ProjectDir = $ProjectDir.TrimEnd('\')

$Stamp = Get-Date -Format "yyyyMMddHHmmss"
$Rand = Get-Random -Minimum 100000 -Maximum 999999
$RunId = $Stamp + "-" + $Rand
$ControlRoot = Join-Path $env:LOCALAPPDATA "lianghua-d02bc02"
$ControlDir = Join-Path $ControlRoot $RunId
$Log = Join-Path $ControlDir "acceptance.log"
$TestDb = "d02bc02_accept_" + $Rand
$PgTestDb = $TestDb + "_tests"
$PgContainer = "d02bc02-pg-" + $RunId
$Network = "d02bc02-net-" + $RunId
$CandidateImage = "lianghua-d02bc02-candidate:" + $RunId
$TestImage = "lianghua-d02bc02-candidate-test:" + $RunId
$DowngradeTarget = "0024_quant2_d02b05_xsrc"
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
$script:TestsCtx = ""
$script:FrozenCtx = ""
$script:EvidenceCtx = ""
$script:C02EvidenceCtx = ""
$script:PgSystemId = ""
$script:MainOk = $false
$script:PreflightOk = $false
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
  # W1 audit: embedded quotes and newlines fail closed; a
  # quoted argument ending in backslashes doubles them so the
  # closing quote cannot be escaped into the next argument.
  if ($Arg.Contains('"')) { throw "argument contains a double quote" }
  if ($Arg.Contains("`r") -or $Arg.Contains("`n")) {
    throw "argument contains a newline"
  }
  if ($Arg -match '\s' -or $Arg -eq "") {
    $escaped = $Arg -replace '(\\+)$', '$1$1'
    return ('"' + $escaped + '"')
  }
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
# D02-B06: EVERY SQL statement this script sends to PostgreSQL
# lives verbatim in this one template table (tokens __NAME__ are
# substituted by Get-Sql). backend/tests/
# test_quant2_d02b06_r1_quality.py extracts these exact strings
# from this file and executes them on a real PostgreSQL, comparing
# each output with the expected value asserted here, so the SQL the
# owner runs can never again differ from the SQL verified in
# development. Root cause of Run 20261218214323-412607: the index
# query concatenated the whole row into ONE select column and then
# used positional "group by 1,2,3,5,6"; position 1 was the
# concatenated expression containing string_agg, which PostgreSQL
# rejects ("aggregate functions are not allowed in GROUP BY").
# The Python catalog test selected separate columns, where the
# same positional GROUP BY is legal, so it never exposed this.
# index_exact therefore groups by explicit column names only.
$script:SqlTemplates = @{
  "server_version" = "show server_version"
  "create_database" = "CREATE DATABASE __DB__"
  "table_count_in" = "select count(*) from information_schema.tables where table_schema='public' and table_name in __TABLES__"
  "table_exists" = "select count(*) from information_schema.tables where table_schema='__SCHEMA__' and table_name='__TABLE__'"
  "index_exact" = "select n.nspname||'|'||t.relname||'|'||i.relname||'|'||string_agg(a.attname,',' order by k.ord)||'|'||case when x.indisunique then 'unique' else 'nonunique' end||'|'||am.amname from pg_index x join pg_class i on i.oid=x.indexrelid join pg_class t on t.oid=x.indrelid join pg_namespace n on n.oid=t.relnamespace join pg_am am on am.oid=i.relam cross join lateral unnest(x.indkey) with ordinality as k(attnum,ord) join pg_attribute a on a.attrelid=t.oid and a.attnum=k.attnum where i.relname='__OBJECT__' group by n.nspname, t.relname, i.relname, x.indisunique, am.amname"
  "constraint_exact" = "select n.nspname||'|'||t.relname||'|'||c.conname from pg_constraint c join pg_class t on t.oid=c.conrelid join pg_namespace n on n.oid=t.relnamespace where c.conname='__OBJECT__' and c.contype::text='__CTYPE__'"
  "pk_columns" = "select string_agg(a.attname,',' order by k.ord) from pg_constraint c join pg_class t on t.oid=c.conrelid cross join lateral unnest(c.conkey) with ordinality as k(attnum,ord) join pg_attribute a on a.attrelid=t.oid and a.attnum=k.attnum where c.conname='__OBJECT__'"
  "constraint_count" = "select count(*) from pg_constraint c join pg_class t on t.oid=c.conrelid join pg_namespace n on n.oid=t.relnamespace where n.nspname='__SCHEMA__' and t.relname='__TABLE__' and c.contype::text='__CTYPE__'"
  "idle_in_transaction" = "select count(*) from pg_stat_activity where state = 'idle in transaction' and pid <> pg_backend_pid()"
  "instance_identity" = "select system_identifier::text from pg_control_system()"
}
function Get-Sql($Name, $Replacements) {
  if (-not $script:SqlTemplates.ContainsKey($Name)) {
    throw ("unknown SQL template " + $Name)
  }
  $sql = $script:SqlTemplates[$Name]
  if ($Replacements) {
    foreach ($key in $Replacements.Keys) {
      $sql = $sql.Replace("__" + $key + "__", [string]$Replacements[$key])
    }
  }
  if ($sql -match '__[A-Z]+__') {
    throw ("unsubstituted SQL template token in " + $Name + ": " + $sql)
  }
  return $sql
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
expected_user = sys.argv[3]
expected_system_id = sys.argv[4]
url = os.environ[key]
engine = sa.create_engine(url)
with engine.connect() as conn:
    row = conn.execute(sa.text(
        "select current_database(), current_user, session_user, "
        "inet_server_addr()::text, "
        "(select system_identifier::text from pg_control_system())"
    )).one()
engine.dispose()
db, user, session_user, addr, system_id = row
print(db)
# R1-P1 P1-01: actual connected database, user and server
# instance must all be this run's isolated acceptance instance.
if db != expected_db:
    sys.stderr.write("identity mismatch: got %r expected %r\n"
                     % (db, expected_db))
    sys.exit(3)
if user != expected_user or session_user != expected_user:
    sys.stderr.write("user mismatch: got %r/%r expected %r\n"
                     % (user, session_user, expected_user))
    sys.exit(5)
if addr is None:
    sys.stderr.write("no server address: not a TCP connection\n")
    sys.exit(4)
if str(system_id) != str(expected_system_id):
    sys.stderr.write("server instance mismatch: got %r expected %r\n"
                     % (system_id, expected_system_id))
    sys.exit(6)
'@
Set-Content -Path (Join-Path $script:HelperDir "identity.py") `
  -Encoding ASCII -Value $identityPy

$verifyManifestPy = @'
import hashlib
import os
import sys

manifest_path = sys.argv[1]
mode = sys.argv[2]  # image | tests
expected = {}
for line in open(manifest_path).read().splitlines():
    if not line.strip():
        continue
    digest, rel = line.split("  ", 1)
    if mode == "image":
        if rel.startswith("backend/app/") or rel.startswith("backend/alembic/"):
            expected["/app/" + rel[len("backend/"):]] = (rel, digest)
        elif rel in ("backend/requirements.txt", "backend/alembic.ini"):
            expected["/app/" + rel[len("backend/"):]] = (rel, digest)
    else:
        if rel.startswith("backend/tests/"):
            expected["/app/" + rel[len("backend/"):]] = (rel, digest)
roots = ["/app/app", "/app/alembic"] if mode == "image" else ["/app/tests"]
actual = set()
for root in roots:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in filenames:
            actual.add(os.path.join(dirpath, name))
if mode == "image":
    for name in os.listdir("/app"):
        path = os.path.join("/app", name)
        if os.path.isfile(path):
            actual.add(path)
bad = []
for path in sorted(set(expected) - actual):
    bad.append(expected[path][0] + " MISSING")
for path in sorted(actual - set(expected)):
    bad.append(path + " EXTRA")
checked = 0
for path in sorted(set(expected) & actual):
    rel, digest = expected[path]
    checked += 1
    if hashlib.sha256(open(path, "rb").read()).hexdigest() != digest:
        bad.append(rel + " HASH")
print("checked", checked, "expected", len(expected),
      "actual", len(actual), "bad", bad)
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

# Required nodes travel by FILE, never by host argv: at 491 nodes
# the docker-run command line exceeded the Windows CreateProcess
# limit ("filename or extension is too long", 2026-12-26 run
# 20261226140119-949658, failure retained). The helper reads the
# exact required_nodes.txt (same file check_junit verifies) and
# runs pytest with those node ids inside the container; a missing,
# empty or duplicated node list fails closed before pytest starts.
$runRequiredPytestPy = @'
import subprocess
import sys

nodes = [line.strip() for line in
         open(sys.argv[1], encoding="ascii") if line.strip()]
if not nodes or len(set(nodes)) != len(nodes):
    sys.stderr.write("required nodes file empty or duplicated\n")
    sys.exit(2)
print("required_nodes_from_file=%d" % len(nodes))
sys.exit(subprocess.call(
    [sys.executable, "-m", "pytest"] + nodes +
    ["-q", "-p", "no:cacheprovider",
     "--junitxml=/accept-out/junit.xml"]))
'@
Set-Content -Path (Join-Path $script:HelperDir `
  "run_required_pytest.py") -Encoding ASCII `
  -Value $runRequiredPytestPy

# D02-B06 unified schema acceptance contract (29 entries: 3 TABLE,
# 3 PK, 12 INDEX, 5 CHECK, 3 FKCOUNT, 3 UNIQUECOUNT). This is the
# single object list the Docker script verifies against the real
# PostgreSQL system catalog; backend/tests/
# test_quant2_d02b06_r1_quality.py parses these exact entries and
# reconciles them with the ORM models and migration 0025, so the
# three cannot drift silently (B04 R1 lesson: a CHECK constraint
# must never be asserted as an INDEX).
$script:SchemaContract = @(
  "TABLE|public|quant2_quality_rule_versions",
  "TABLE|public|quant2_quality_runs",
  "TABLE|public|quant2_quality_adjudications",
  "PK|public|quant2_quality_rule_versions|quant2_quality_rule_versions_pkey|id",
  "PK|public|quant2_quality_runs|quant2_quality_runs_pkey|id",
  "PK|public|quant2_quality_adjudications|quant2_quality_adjudications_pkey|id",
  "INDEX|public|quant2_quality_rule_versions|ix_q2_quality_rule_pit|data_domain,available_at|nonunique|btree",
  "INDEX|public|quant2_quality_rule_versions|ix_quant2_quality_rule_versions_config_hash|config_hash|nonunique|btree",
  "INDEX|public|quant2_quality_rule_versions|ix_quant2_quality_rule_versions_data_domain|data_domain|nonunique|btree",
  "INDEX|public|quant2_quality_rule_versions|ix_quant2_quality_rule_versions_rule_version|rule_version|nonunique|btree",
  "INDEX|public|quant2_quality_runs|ix_q2_quality_run_pit|data_domain,cutoff,available_at|nonunique|btree",
  "INDEX|public|quant2_quality_runs|ix_quant2_quality_runs_data_domain|data_domain|nonunique|btree",
  "INDEX|public|quant2_quality_runs|ix_quant2_quality_runs_input_hash|input_hash|nonunique|btree",
  "INDEX|public|quant2_quality_runs|ix_quant2_quality_runs_status|status|nonunique|btree",
  "INDEX|public|quant2_quality_adjudications|ix_q2_quality_adj_pit|issue_id,available_at|nonunique|btree",
  "INDEX|public|quant2_quality_adjudications|ix_quant2_quality_adjudications_adjudication_hash|adjudication_hash|nonunique|btree",
  "INDEX|public|quant2_quality_adjudications|ix_quant2_quality_adjudications_issue_id|issue_id|nonunique|btree",
  "INDEX|public|quant2_quality_adjudications|ix_quant2_quality_adjudications_run_id|run_id|nonunique|btree",
  "CHECK|public|quant2_quality_rule_versions|ck_q2_quality_rule_hash",
  "CHECK|public|quant2_quality_runs|ck_q2_quality_run_avail",
  "CHECK|public|quant2_quality_runs|ck_q2_quality_run_status",
  "CHECK|public|quant2_quality_adjudications|ck_q2_quality_adj_decision",
  "CHECK|public|quant2_quality_adjudications|ck_q2_quality_adj_never_formal",
  "FKCOUNT|public|quant2_quality_rule_versions|0",
  "UNIQUECOUNT|public|quant2_quality_rule_versions|1",
  "FKCOUNT|public|quant2_quality_runs|0",
  "UNIQUECOUNT|public|quant2_quality_runs|1",
  "FKCOUNT|public|quant2_quality_adjudications|0",
  "UNIQUECOUNT|public|quant2_quality_adjudications|0"
)

# D02-B06 frozen-spec contract: name|repo-relative path|expected
# RAW SHA256 of the Git blob (A02 freeze record, R1.2). The owner
# failure Run 20261218222059-221296: core.autocrlf=true made the
# working-tree copies CRLF (raw 0/6, LF-normalized 6/6, content
# mismatch 0/6) and the script mounted that working-tree directory
# into the test container, so the raw-byte frozen test failed.
# Fix: extract each file as binary bytes from the LOCKED commit
# into a controlled directory outside the work tree, verify raw
# SHA256 6/6 against this table AND the candidate manifest, verify
# the working-tree copy differs only by the proven CRLF conversion,
# and mount ONLY the verified controlled directory read-only.
# Expected hashes and the frozen files themselves are never changed.
$script:FrozenSpec = @(
  "A02-PIT-DATA-SPEC.md|docs/quant/s02-4/A02-PIT-DATA-SPEC.md|79a76a1cda571c252e7f7e4772f7d214c7b3469b150c88f0cf473a732f97a671",
  "A02-DATA-DICTIONARY.md|docs/quant/s02-4/A02-DATA-DICTIONARY.md|a8de94a41814b451e92a7cfa32cf5f5bdd3975b3879a95c68b54aae88f4268b9",
  "A02-DATA-FOUNDATION-DESIGN.md|docs/quant/s02-4/A02-DATA-FOUNDATION-DESIGN.md|8e6ffd7434692b734c594ff2d5ea5e46f05e7756f3c9e1dd7baa23c74f3e4edd",
  "A02-ACCEPTANCE-CRITERIA.md|docs/quant/s02-4/A02-ACCEPTANCE-CRITERIA.md|39004e4f3361cfcd5fdae789d129968451cf4652b3196e2247cca9d0377ae80c",
  "A02-DATA-SOURCE-MATRIX.md|docs/quant/s02-4/A02-DATA-SOURCE-MATRIX.md|f02f5213d801e6cbfa36e9634679e3273d1a12ae0fc31bd0064153a2b5be3627",
  "A02-FINAL-REVIEW-R1.2.md|docs/quant/s02-4/A02-FINAL-REVIEW-R1.2.md|18fc1ee81c89cb24c123977aa9ed4ce29d2616042c54ed72474364d1b43cd6a3"
)

# Fixed required test nodes: 92 D02-B06 + 20 C01 + 9 C01-R1
# + 6 C01-R1-P1 + 7 C01-R1-P2 counterexample/contract regression
# nodes (134 total)
# (JUnit expected must equal seen). Script-static test reads this
# script via the hash-verified read-only mount at
# $env:D02B06_ACCEPTANCE_SCRIPT inside the test container.
$script:RequiredNodes = @(
  "tests/test_quant2_d02b06_quality.py::test_b06_missing_expected_explainable_vs_unknown",
  "tests/test_quant2_d02b06_quality.py::test_b06_missing_denominator_unknown_calendar_not_zero_filled",
  "tests/test_quant2_d02b06_quality.py::test_b06_missing_clean_pass",
  "tests/test_quant2_d02b06_quality.py::test_b06_anomaly_ohlc_negative_volume_currency_unit",
  "tests/test_quant2_d02b06_quality.py::test_b06_anomaly_jump_and_scale_unexplained_vs_corp_explained",
  "tests/test_quant2_d02b06_quality.py::test_b06_anomaly_nonpositive_price",
  "tests/test_quant2_d02b06_quality.py::test_b06_stale_at_historical_cutoff",
  "tests/test_quant2_d02b06_quality.py::test_b06_stale_boundary_exact_threshold_not_stale",
  "tests/test_quant2_d02b06_quality.py::test_b06_duplicate_payload_vs_revision_vs_weak_identity",
  "tests/test_quant2_d02b06_quality.py::test_b06_leakage_equal_cutoff_batch_fails",
  "tests/test_quant2_d02b06_quality.py::test_b06_leakage_null_d_quarantined_in_research_section",
  "tests/test_quant2_d02b06_quality.py::test_b06_leakage_future_evidence_invisible",
  "tests/test_quant2_d02b06_quality.py::test_b06_valid_before_cutoff_counts",
  "tests/test_quant2_d02b06_quality.py::test_b06_backfill_claimed_fails_unclaimed_warns_ratio",
  "tests/test_quant2_d02b06_quality.py::test_b06_backfill_basis_distribution",
  "tests/test_quant2_d02b06_quality.py::test_b06_config_invalid_rejected",
  "tests/test_quant2_d02b06_quality.py::test_b06_rule_version_immutable_config",
  "tests/test_quant2_d02b06_quality.py::test_b06_run_persists_issues_idempotent",
  "tests/test_quant2_d02b06_quality.py::test_b06_run_rollback_on_failure",
  "tests/test_quant2_d02b06_quality.py::test_b06_coverage_report_domains_and_unbuilt",
  "tests/test_quant2_d02b06_quality.py::test_b06_adjudication_never_grants_formal",
  "tests/test_quant2_d02b06_quality.py::test_b06_historical_quality_strict_visibility",
  "tests/test_quant2_d02b06_quality.py::test_b06_switches_default_off",
  "tests/test_quant2_d02b06_quality.py::test_b06_api_default_off_login_csrf_operator",
  "tests/test_quant2_d02b06_quality.py::test_b06c_contract_matches_orm",
  "tests/test_quant2_d02b06_quality.py::test_b06c_wrong_object_name_detected",
  "tests/test_quant2_d02b06_quality.py::test_b06_frozen_spec_unchanged",
  "tests/test_quant2_d02b06_quality.py::test_b06_script_nodes_and_head",
  "tests/test_quant2_d02b06_quality.py::test_b06_script_sql_templates_and_env_gates",
  "tests/test_quant2_d02b06_quality.py::test_b06_migration_roundtrip_nonempty_blocked",
  "tests/test_quant2_d02b06_quality.py::test_b06_pg_constraints_real",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_empty_domain_unknown_denominator_not_pass",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_zero_close_not_valid",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_price_10_to_0_and_illegal_numerics_no_crash",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_case_h_same_payload_versions_counted_once",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_revision_a_b_a",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_future_version_existence_vs_section_claim",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_future_version_does_not_mask_stale",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_post_cutoff_cannot_fill_missing",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_input_hash_sensitivity_and_db_idempotency",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_conflicted_evidence_not_valid",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_fund_daily_growth_orm_adaptation",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_config_strict_types",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_missing_ratio_limit_gates",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_unified_validity_check_equals_coverage",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_rule_registry_and_adjudication_binding",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_script_paths_exist_in_locked_tree",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_script_preflight_missing_file_negative",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_script_nodes_include_r1_and_count",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_docker_layout_missing_mount_fails",
  "tests/test_quant2_d02b06_r1_quality.py::test_b06r1_script_sql_templates_execute_on_real_pg",
  "tests/test_quant2_d02b06_r2_quality.py::test_b06r2_b05_verified_positive_current_vs_historical",
  "tests/test_quant2_d02b06_r2_quality.py::test_b06r2_b05_binding_failure_never_counted",
  "tests/test_quant2_d02b06_r2_quality.py::test_b06r2_verification_cutoff_equal_observed_not_valid",
  "tests/test_quant2_d02b06_r2_quality.py::test_b06r2_census_future_and_null_never_valid",
  "tests/test_quant2_d02b06_r2_quality.py::test_b06r2_section_leakage_qualified_zero_and_real_ids",
  "tests/test_quant2_d02b06_r2_quality.py::test_b06r2_corp_identity_scoped_by_security_and_event",
  "tests/test_quant2_d02b06_r2_quality.py::test_b06r2_corp_identity_revision_weak_and_bridge",
  "tests/test_quant2_d02b06_r2_quality.py::test_b06r2_recent_invalid_does_not_mask_stale",
  "tests/test_quant2_d02b06_r2_quality.py::test_b06r2_registered_rule_run_coverage_consistent",
  "tests/test_quant2_d02b06_r2_quality.py::test_b06r2_input_hash_order_independent",
  "tests/test_quant2_d02b06_r2_quality.py::test_b06r2_duplicate_expected_keys_denominator",
  "tests/test_quant2_d02b06_r2_quality.py::test_b06r2_unknown_unit_and_missing_evidence",
  "tests/test_quant2_d02b06_r2_quality.py::test_b06r2_api_rule_and_section_audit_chain",
  "tests/test_quant2_d02b06_r2_quality.py::test_b06r2_script_nodes_include_r2_and_count",
  "tests/test_quant2_d02b06_r3_quality.py::test_b06r3_valid_historical_plus_later_invalid_evidence",
  "tests/test_quant2_d02b06_r3_quality.py::test_b06r3_same_identity_current_and_historical_coexist",
  "tests/test_quant2_d02b06_r3_quality.py::test_b06r3_census_pit_agree_future_revision_ignored",
  "tests/test_quant2_d02b06_r3_quality.py::test_b06r3_backfill_section_rejected",
  "tests/test_quant2_d02b06_r3_quality.py::test_b06r3_current_evidence_section_rejected_historical_ok",
  "tests/test_quant2_d02b06_r3_quality.py::test_b06r3_duplicate_unknown_ids_rejected_and_hashed",
  "tests/test_quant2_d02b06_r3_quality.py::test_b06r3_fund_anomaly_boolean_vs_real_dividend",
  "tests/test_quant2_d02b06_r3_quality.py::test_b06r3_missing_reason_fictitious_vs_real_calendar",
  "tests/test_quant2_d02b06_r3_quality.py::test_b06r3_metadata_conflict_order_independent",
  "tests/test_quant2_d02b06_r3_quality.py::test_b06r3_api_service_coverage_persisted_consistent",
  "tests/test_quant2_d02b06_r3_quality.py::test_b06r3_script_nodes_include_r3_and_count",
  "tests/test_quant2_d02b06_r3p1_quality.py::test_b06r3p1_historical_section_unclaimed_current_ok",
  "tests/test_quant2_d02b06_r3p1_quality.py::test_b06r3p1_fail_section_never_research_input",
  "tests/test_quant2_d02b06_r3p1_quality.py::test_b06r3p1_missing_kind_and_exact_identity",
  "tests/test_quant2_d02b06_r3p1_quality.py::test_b06r3p1_calendar_superseded_and_invalid",
  "tests/test_quant2_d02b06_r3p1_quality.py::test_b06r3p1_collection_failed_exact_run",
  "tests/test_quant2_d02b06_r3p1_quality.py::test_b06r3p1_not_listed_and_unsupported_reasons",
  "tests/test_quant2_d02b06_r3p1_quality.py::test_b06r3p1_dividend_effective_version_and_numeric",
  "tests/test_quant2_d02b06_r3p1_quality.py::test_b06r3p1_corp_implemented_and_numeric",
  "tests/test_quant2_d02b06_r3p1_quality.py::test_b06r3p1_pure_explanation_semantics",
  "tests/test_quant2_d02b06_r3p1_quality.py::test_b06r3p1_script_nodes_include_r3p1_and_count",
  "tests/test_quant2_d02b06_r3p2_quality.py::test_b06r3p2_section_context_scale_jump_not_bypassed",
  "tests/test_quant2_d02b06_r3p2_quality.py::test_b06r3p2_section_context_fund_nav_scale",
  "tests/test_quant2_d02b06_r3p2_quality.py::test_b06r3p2_not_listed_auto_verification_closed",
  "tests/test_quant2_d02b06_r3p2_quality.py::test_b06r3p2_no_independent_prior_stays_pending",
  "tests/test_quant2_d02b06_r3p2_quality.py::test_b06r3p2_etf_prior_close_baseline",
  "tests/test_quant2_d02b06_r3p2_quality.py::test_b06r3p2_script_nodes_include_r3p2_and_count",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_01_legacy_complete_history_no_pit_blocked",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_02_available_equal_cutoff_excluded",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_03_post_cutoff_revision_not_claimable",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_04_d_level_null_available_blocked",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_05_quarantine_and_conflict_blocked",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_06_local_pass_global_still_blocked",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_07_direct_service_calls_blocked",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_08_old_run_id_ranking_archive_only",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_09_latest_cache_paths_archive_only",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_10_factor_experiment_reconsumption_blocked",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_11_forged_eligible_params_blocked",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_12_ordinary_user_governance_write_denied",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_13_operator_admin_cannot_bypass_data_gate",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_14_queued_background_job_never_executes",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_15_blocked_creates_no_formal_result",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_16_raw_browse_and_personal_paths_ok",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_gate_contract_fields_and_global_state",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_frozen_spec_unchanged",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_script_nodes_head_and_env_gates",
  "tests/test_quant2_d02bc01_research_gate.py::test_c01_pg_gate_real",
  "tests/test_quant2_d02bc01_r1_gate.py::test_c01r1_job_out_archive_metadata_only",
  "tests/test_quant2_d02bc01_r1_gate.py::test_c01r1_frontend_gate_consumption_static",
  "tests/test_quant2_d02bc01_r1_gate.py::test_c01r1_validation_scoring_never_called",
  "tests/test_quant2_d02bc01_r1_gate.py::test_c01r1_call_worker_gate_before_http",
  "tests/test_quant2_d02bc01_r1_gate.py::test_c01r1_worker_infer_boundary_blocked",
  "tests/test_quant2_d02bc01_r1_gate.py::test_c01r1_get_configs_no_implicit_write",
  "tests/test_quant2_d02bc01_r1_gate.py::test_c01r1_latest_experiment_projection",
  "tests/test_quant2_d02bc01_r1_gate.py::test_c01r1_pg_url_guard_refuses_unknown",
  "tests/test_quant2_d02bc01_r1_gate.py::test_c01r1_script_nodes_and_stage_naming",
  "tests/test_quant2_d02bc01_r1p1_gate.py::test_c01r1p1_manifest_whitelist_covers_required",
  "tests/test_quant2_d02bc01_r1p1_gate.py::test_c01r1p1_docker_env_mount_consistency",
  "tests/test_quant2_d02bc01_r1p1_gate.py::test_c01r1p1_frontend_forecast_chart_gate_blocked",
  "tests/test_quant2_d02bc01_r1p1_gate.py::test_c01r1p1_pg_isolation_identity_guard",
  "tests/test_quant2_d02bc01_r1p1_gate.py::test_c01r1p1_validation_matured_scoring_never_called",
  "tests/test_quant2_d02bc01_r1p1_gate.py::test_c01r1p1_script_nodes_and_stage",
  "tests/test_quant2_d02bc01_r1p2_gate.py::test_c01r1p2_frontend_async_gate_wiring",
  "tests/test_quant2_d02bc01_r1p2_gate.py::test_c01r1p2_frontend_gate_state_matrix",
  "tests/test_quant2_d02bc01_r1p2_gate.py::test_c01r1p2_pg_identity_failure_no_ddl_counts",
  "tests/test_quant2_d02bc01_r1p2_gate.py::test_c01r1p2_pg_schema_create_failure_no_cleanup",
  "tests/test_quant2_d02bc01_r1p2_gate.py::test_c01r1p2_pg_legit_cleanup_only_created_schema",
  "tests/test_quant2_d02bc01_r1p2_gate.py::test_c01r1p2_external_pg_requires_full_credentials",
  "tests/test_quant2_d02bc01_r1p2_gate.py::test_c01r1p2_script_nodes_and_stage",
  "tests/test_quant2_d02bc02_calendar.py::test_c02_evidence_binding_and_tamper_rejected",
  "tests/test_quant2_d02bc02_calendar.py::test_c02_collection_budget_one_per_year",
  "tests/test_quant2_d02bc02_calendar.py::test_c02_no_weekday_inference_weekend_makeup_unknown",
  "tests/test_quant2_d02bc02_calendar.py::test_c02_half_day_and_temporary_closure",
  "tests/test_quant2_d02bc02_calendar.py::test_c02_leap_cross_year_and_dst_boundaries",
  "tests/test_quant2_d02bc02_calendar.py::test_c02_available_equal_cutoff_excluded_and_backfill_not_a",
  "tests/test_quant2_d02bc02_calendar.py::test_c02_dual_source_conflict_and_pseudo_independence",
  "tests/test_quant2_d02bc02_calendar.py::test_c02_r1_r6_ruled_a_safe_defaults_kept",
  "tests/test_quant2_d02bc02_calendar.py::test_c02_fund_policy_pit_version_and_category_not_cycle",
  "tests/test_quant2_d02bc02_calendar.py::test_c02_fund_pause_and_open_vs_underlying",
  "tests/test_quant2_d02bc02_calendar.py::test_c02_denominator_unknown_blocks",
  "tests/test_quant2_d02bc02_calendar.py::test_c02_script_nodes_contract",
  "tests/test_quant2_d02bc02_calendar.py::test_c02_frozen_spec_unchanged",
  "tests/test_quant2_d02bc02_r1_calendar.py::test_c02r1_docker_naming_matches_c01_guard",
  "tests/test_quant2_d02bc02_r1_calendar.py::test_c02r1_hash_string_only_never_verified",
  "tests/test_quant2_d02bc02_r1_calendar.py::test_c02r1_caller_upstream_strings_no_independence",
  "tests/test_quant2_d02bc02_r1_calendar.py::test_c02r1_unreviewed_official_and_alias_not_confirmed",
  "tests/test_quant2_d02bc02_r1_calendar.py::test_c02r1_same_instant_conflicting_versions_not_picked",
  "tests/test_quant2_d02bc02_r1_calendar.py::test_c02r1_fund_policy_disqualifiers_enforced",
  "tests/test_quant2_d02bc02_r1_calendar.py::test_c02r1_b06_coverage_denominator_wiring",
  "tests/test_quant2_d02bc02_r1_calendar.py::test_c02r1_b06_coverage_route_integration",
  "tests/test_quant2_d02bc02_r1_calendar.py::test_c02r1_real_evidence_index_hashes",
  "tests/test_quant2_d02bc02_r1_calendar.py::test_c02r1_script_nodes_contract",
  "tests/test_quant2_d02bc02_r1p1_calendar.py::test_c02r1p1_docker_evidence_context_contract",
  "tests/test_quant2_d02bc02_r1p1_calendar.py::test_c02r1p1_evidence_dir_docker_fail_closed",
  "tests/test_quant2_d02bc02_r1p1_calendar.py::test_c02r1p1_reversed_range_service_and_coverage",
  "tests/test_quant2_d02bc02_r1p1_calendar.py::test_c02r1p1_reversed_and_partial_range_http_422",
  "tests/test_quant2_d02bc02_r1p1_calendar.py::test_c02r1p1_evidence_verdict_requires_registered_binding",
  "tests/test_quant2_d02bc02_r1p1_calendar.py::test_c02r1p1_fund_open_requires_authority_admitted_rows",
  "tests/test_quant2_d02bc02_r1p1_calendar.py::test_c02r1p1_policy_field_strength",
  "tests/test_quant2_d02bc02_r1p1_calendar.py::test_c02r1p1_lineage_blocked_no_unknown_pollution",
  "tests/test_quant2_d02bc02_r1p1_calendar.py::test_c02r1p1_script_nodes_contract",
  "tests/test_quant2_d02bc02_r2a_calendar.py::test_c02r2a_original_store_dedupe_tamper_missing_unreviewed",
  "tests/test_quant2_d02bc02_r2a_calendar.py::test_c02r2a_evidence_types_never_upgrade",
  "tests/test_quant2_d02bc02_r2a_calendar.py::test_c02r2a_lineage_migration_audit_and_independence",
  "tests/test_quant2_d02bc02_r2a_calendar.py::test_c02r2a_dual_source_not_executed_semantics",
  "tests/test_quant2_d02bc02_r2a_calendar.py::test_c02r2a_fund_code_strict_and_identity",
  "tests/test_quant2_d02bc02_r2a_calendar.py::test_c02r2a_coverage_span_and_unknown_cap",
  "tests/test_quant2_d02bc02_r2a_calendar.py::test_c02r2a_coverage_span_http_422",
  "tests/test_quant2_d02bc02_r2a_calendar.py::test_c02r2a_policy_same_instant_conflict_order_independent",
  "tests/test_quant2_d02bc02_r2a_calendar.py::test_c02r2a_script_nodes_contract",
  "tests/test_quant2_d02bc02_r2ar1_calendar.py::test_c02r2ar1_identity_future_backfill_invisible",
  "tests/test_quant2_d02bc02_r2ar1_calendar.py::test_c02r2ar1_identity_available_equal_cutoff_excluded",
  "tests/test_quant2_d02bc02_r2ar1_calendar.py::test_c02r2ar1_identity_null_d_quality_and_empty",
  "tests/test_quant2_d02bc02_r2ar1_calendar.py::test_c02r2ar1_identity_expired_and_not_yet_valid",
  "tests/test_quant2_d02bc02_r2ar1_calendar.py::test_c02r2ar1_identity_historical_revision_by_cutoff",
  "tests/test_quant2_d02bc02_r2ar1_calendar.py::test_c02r2ar1_identity_conflict_unresolved",
  "tests/test_quant2_d02bc02_r2ar1_calendar.py::test_c02r2ar1_fund_open_same_cutoff_and_mandatory_code",
  "tests/test_quant2_d02bc02_r2ar1_calendar.py::test_c02r2ar1_fund_code_ascii_fullmatch_unified",
  "tests/test_quant2_d02bc02_r2ar1_calendar.py::test_c02r2ar1_store_restart_recovers_records_chain_review",
  "tests/test_quant2_d02bc02_r2ar1_calendar.py::test_c02r2ar1_store_idempotent_identity_and_review_binding",
  "tests/test_quant2_d02bc02_r2ar1_calendar.py::test_c02r2ar1_store_crash_tamper_missing_recovery",
  "tests/test_quant2_d02bc02_r2ar1_calendar.py::test_c02r2ar1_script_nodes_contract",
  "tests/test_quant2_d02bc02_r2ar1p1_calendar.py::test_c02r2ar1p1_index_missing_newline_kept_append_restarts",
  "tests/test_quant2_d02bc02_r2ar1p1_calendar.py::test_c02r2ar1p1_index_incomplete_tail_and_empty",
  "tests/test_quant2_d02bc02_r2ar1p1_calendar.py::test_c02r2ar1p1_index_nonfinal_and_terminated_corrupt_refused",
  "tests/test_quant2_d02bc02_r2ar1p1_calendar.py::test_c02r2ar1p1_review_trusted_context_separation",
  "tests/test_quant2_d02bc02_r2ar1p1_calendar.py::test_c02r2ar1p1_verify_five_states_never_admissible",
  "tests/test_quant2_d02bc02_r2ar1p1_calendar.py::test_c02r2ar1p1_two_instances_interleaved_serialized",
  "tests/test_quant2_d02bc02_r2ar1p1_calendar.py::test_c02r2ar1p1_second_writer_rejected_while_lock_held",
  "tests/test_quant2_d02bc02_r2ar1p1_calendar.py::test_c02r2ar1p1_multiprocess_concurrent_writers",
  "tests/test_quant2_d02bc02_r2ar1p1_calendar.py::test_c02r2ar1p1_writer_crash_lock_released_restart",
  "tests/test_quant2_d02bc02_r2ar1p1_calendar.py::test_c02r2ar1p1_business_db_script_identity_contract",
  "tests/test_quant2_d02bc02_r2ar1p2_calendar.py::test_c02r2ar1p2_source_class_four_types",
  "tests/test_quant2_d02bc02_r2ar1p2_calendar.py::test_c02r2ar1p2_trusted_time_no_caller_backfill",
  "tests/test_quant2_d02bc02_r2ar1p2_calendar.py::test_c02r2ar1p2_principal_runtime_types_normalization",
  "tests/test_quant2_d02bc02_r2ar1p2_calendar.py::test_c02r2ar1p2_replay_semantic_validation_quarantine",
  "tests/test_quant2_d02bc02_r2ar1p2_calendar.py::test_c02r2ar1p2_replay_legacy_unproven_and_restart",
  "tests/test_quant2_d02bc02_r2ar1p2_calendar.py::test_c02r2ar1p2_windows_persistence_writable_fsync",
  "tests/test_quant2_d02bc02_r2ar1p2_calendar.py::test_c02r2ar1p2_ps_selftest_thirteen_scenarios_contract",
  "tests/test_quant2_d02bc02_r2ar1p2_calendar.py::test_c02r2ar1p2_script_nodes_and_evidence_contract",
  "tests/test_quant2_d02bc02_r2ar1p21_calendar.py::test_c02r2ar1p21_review_auth_method_strict_replay",
  "tests/test_quant2_d02bc02_r2ar1p21_calendar.py::test_c02r2ar1p21_legacy_review_without_auth_not_upgraded",
  "tests/test_quant2_d02bc02_r2ar1p21_calendar.py::test_c02r2ar1p21_replay_semantics_not_weakened",
  "tests/test_quant2_d02bc02_r2ar1p21_calendar.py::test_c02r2ar1p21_script_nodes_contract",
  "tests/test_quant2_d02bc02_r2ar1p22_calendar.py::test_c02r2ar1p22_a_coverage_date_type_contract",
  "tests/test_quant2_d02bc02_r2ar1p22_calendar.py::test_c02r2ar1p22_b_notice_no_type_contract",
  "tests/test_quant2_d02bc02_r2ar1p22_calendar.py::test_c02r2ar1p22_c_license_scope_type_contract",
  "tests/test_quant2_d02bc02_r2ar1p22_calendar.py::test_c02r2ar1p22_d_published_claimed_time_contract",
  "tests/test_quant2_d02bc02_r2ar1p22_calendar.py::test_c02r2ar1p22_e_restart_recovery_no_drift",
  "tests/test_quant2_d02bc02_r2ar1p22_calendar.py::test_c02r2ar1p22_f_illegal_put_isolation",
  "tests/test_quant2_d02bc02_r2ar1p22_calendar.py::test_c02r2ar1p22_g_principal_control_characters",
  "tests/test_quant2_d02bc02_r2ar1p22_calendar.py::test_c02r2ar1p22_script_nodes_contract",
  "tests/test_quant2_d02bc02_r5_fund_policy.py::test_r5_append_and_pit_select",
  "tests/test_quant2_d02bc02_r5_fund_policy.py::test_r5_future_and_null_available_never_visible",
  "tests/test_quant2_d02bc02_r5_fund_policy.py::test_r5_expired_and_not_yet_effective",
  "tests/test_quant2_d02bc02_r5_fund_policy.py::test_r5_append_structural_rejections",
  "tests/test_quant2_d02bc02_r5_fund_policy.py::test_r5_duplicate_version_conflict_and_append_only",
  "tests/test_quant2_d02bc02_r5_fund_policy.py::test_r5_evidence_announcement_must_be_verified",
  "tests/test_quant2_d02bc02_r5_fund_policy.py::test_r5_migration_head_and_nonempty_downgrade_blocked",
  "tests/test_quant2_c04_observation_log.py::test_c04_register_new_and_pit_read",
  "tests/test_quant2_c04_observation_log.py::test_c04_no_backfill_parameter_and_claimed_never_earlier",
  "tests/test_quant2_c04_observation_log.py::test_c04_future_claimed_rejected",
  "tests/test_quant2_c04_observation_log.py::test_c04_idempotent_reobservation",
  "tests/test_quant2_c04_observation_log.py::test_c04_changed_content_version_chain",
  "tests/test_quant2_c04_observation_log.py::test_c04_structural_rejections_and_append_only",
  "tests/test_quant2_c04_observation_log.py::test_c04_migration_head_and_nonempty_downgrade_blocked",
  "tests/test_quant2_c04_observation_wiring.py::test_wiring_default_off_registers_nothing",
  "tests/test_quant2_c04_observation_wiring.py::test_wiring_profile_and_nav_observed_idempotent",
  "tests/test_quant2_c04_observation_wiring.py::test_wiring_holdings_and_market_observed",
  "tests/test_quant2_c04_observation_wiring.py::test_wiring_news_observed_idempotent",
  "tests/test_quant2_c04_observation_wiring.py::test_wiring_collection_failure_registers_nothing",
  "tests/test_quant2_c04_observation_wiring.py::test_wiring_registration_failure_keeps_collection",
  "tests/test_quant2_c04_observation_wiring.py::test_wiring_canonical_hash_content_only",
  "tests/test_quant2_s09_sim_ledger.py::test_s09_default_off_rejects",
  "tests/test_quant2_s09_sim_ledger.py::test_s09_cutoff_before_after_and_weekend",
  "tests/test_quant2_s09_sim_ledger.py::test_s09_unconfirmed_not_in_positions_and_cash_reserved",
  "tests/test_quant2_s09_sim_ledger.py::test_s09_confirm_t1_fee_and_missing_nav_stays_pending",
  "tests/test_quant2_s09_sim_ledger.py::test_s09_redeem_freeze_confirm_cash_arrival_separate",
  "tests/test_quant2_s09_sim_ledger.py::test_s09_insufficient_and_unknown_cash_lag_never_settles",
  "tests/test_quant2_s09_sim_ledger.py::test_s09_curve_drawdown_benchmark_and_isolation",
  "tests/test_quant2_s09_sim_ledger.py::test_s09_migration_head_and_nonempty_downgrade_blocked",
  "tests/test_quant2_s09_sim_ledger.py::test_s09_owner_isolation_cross_user_rejected",
  "tests/test_quant2_s09_sim_ledger.py::test_s09_migration_0029_owner_column_and_existing_rows_refused",
  "tests/test_quant2_c05_etf_tracking.py::test_c05_switch_default_off_blocks",
  "tests/test_quant2_c05_etf_tracking.py::test_c05_iopv_status_explicit_blocked",
  "tests/test_quant2_c05_etf_tracking.py::test_c05_census_denominator_unknown_missing_invalid",
  "tests/test_quant2_c05_etf_tracking.py::test_c05_census_conflict_isolated",
  "tests/test_quant2_c05_etf_tracking.py::test_c05_premium_scan_ok_and_blocked",
  "tests/test_quant2_c05_etf_tracking.py::test_c05_api_switch_gate",
  "tests/test_quant2_c07_c08_industry_commodity.py::test_c07_c08_switches_default_off_block",
  "tests/test_quant2_c07_c08_industry_commodity.py::test_c07_no_evidence_unknown_and_missing",
  "tests/test_quant2_c07_c08_industry_commodity.py::test_c07_current_snapshot_backfill_refused",
  "tests/test_quant2_c07_c08_industry_commodity.py::test_c07_pit_selection_future_and_null_invisible",
  "tests/test_quant2_c07_c08_industry_commodity.py::test_c07_duplicate_version_and_constituent_refused",
  "tests/test_quant2_c07_c08_industry_commodity.py::test_c08_missing_explicit_and_rollover_blocked",
  "tests/test_quant2_c07_c08_industry_commodity.py::test_c08_rollover_pit_and_night_session",
  "tests/test_quant2_c07_c08_industry_commodity.py::test_c08_invalid_contract_and_unknown_rollover_contract",
  "tests/test_quant2_c07_c08_industry_commodity.py::test_all_alembic_revision_ids_fit_varchar32",
  "tests/test_quant2_c05_c08_audit_regression.py::test_p0_forged_past_claim_never_backfills",
  "tests/test_quant2_c05_c08_audit_regression.py::test_p0_direct_row_forged_available_not_pit_visible",
  "tests/test_quant2_c05_c08_audit_regression.py::test_p1_1_census_canonical_dedup",
  "tests/test_quant2_c05_c08_audit_regression.py::test_p1_2_constituent_interval_overlap_weight",
  "tests/test_quant2_c05_c08_audit_regression.py::test_p1_3_overlapping_versions_conflict_isolated",
  "tests/test_quant2_c05_c08_audit_regression.py::test_p1_4_constituent_batch_atomic",
  "tests/test_quant2_c05_c08_audit_regression.py::test_p1_5_night_session_shanghai_and_post_midnight",
  "tests/test_quant2_c05_c08_audit_regression.py::test_p1_6_rollover_product_chain_and_expiry",
  "tests/test_quant2_c05_c08_audit_regression.py::test_p1_7_c05_api_csrf_limit_disabled",
  "tests/test_quant2_c05_c08_audit_regression.py::test_p1_8_shanghai_observation_date_and_naive",
  "tests/test_quant2_c05_c08_audit_regression.py::test_p1_9_db_constraints_delivery_and_rollover_fk",
  "tests/test_quant2_c05_c08_audit_regression.py::test_p2_empty_universe_and_status_not_optimistic",
  "tests/test_quant2_c05_c08_audit_regression.py::test_p2_census_claims_and_blocked_premium_forced_none",
  "tests/test_quant2_s10_system_acceptance.py::test_s10_switch_default_off_disabled",
  "tests/test_quant2_s10_system_acceptance.py::test_s10_evaluate_takes_no_caller_status",
  "tests/test_quant2_s10_system_acceptance.py::test_s10_overall_not_ready_while_blocked",
  "tests/test_quant2_s10_system_acceptance.py::test_s10_engineering_pass_never_upgrades_data",
  "tests/test_quant2_s10_system_acceptance.py::test_s10_live_switch_on_downgrades_safety",
  "tests/test_quant2_s10_system_acceptance.py::test_s10_alembic_single_head_0032",
  "tests/test_quant2_s10_system_acceptance.py::test_s10_api_master_off_404_and_switch_off_403",
  "tests/test_quant2_s10_system_acceptance.py::test_s10_api_evaluated_and_unauthenticated",
  "tests/test_quant2_c06_corp_action_evidence.py::test_c06_switch_default_off_and_samples_pending_blocked",
  "tests/test_quant2_c06_corp_action_evidence.py::test_c06_register_official_binding_pending_no_available",
  "tests/test_quant2_c06_corp_action_evidence.py::test_c06_tampered_hash_rejected_register_and_review",
  "tests/test_quant2_c06_corp_action_evidence.py::test_c06_domain_whitelist_exact",
  "tests/test_quant2_c06_corp_action_evidence.py::test_c06_self_review_and_role_separation",
  "tests/test_quant2_c06_corp_action_evidence.py::test_c06_verified_available_max_and_strict_pit",
  "tests/test_quant2_c06_corp_action_evidence.py::test_c06_transcription_never_upgrades_to_official",
  "tests/test_quant2_c06_corp_action_evidence.py::test_c06_idempotent_and_aba_revision_chain",
  "tests/test_quant2_c06_corp_action_evidence.py::test_c06_hash_only_pending_review_requires_bytes",
  "tests/test_quant2_c06_corp_action_evidence.py::test_c06_rejected_terminal_and_review_conflict",
  "tests/test_quant2_c06_corp_action_evidence.py::test_c06_time_and_type_contracts",
  "tests/test_quant2_c06_corp_action_evidence.py::test_c06_db_checks_lock_admissible_and_separation",
  "tests/test_quant2_c06_corp_action_evidence.py::test_c06_migration_roundtrip_and_nonempty_downgrade_blocked",
  "tests/test_quant2_c06_corp_action_evidence.py::test_c06_api_gates",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_switch_default_off_and_status_partial_blocked",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_deterministic_selection_targets_candidate_not_formal",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_insufficient_universe_shortfall_never_padded",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_targets_floor_and_type_contracts",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_quota_caps_and_source_authorisation",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_lifecycle_stratified_proportional",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_rare_lifecycle_stratum_not_rounded_out",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_subject_id_evidence_only_verified",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_fee_and_legacy_nav_recorded_selection_blind",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_batch_day_quota_and_category_interleave",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_idempotent_revision_chain_aba",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_execute_always_blocked_no_provider_wiring",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_db_checks_lock_authorisation_and_status",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_tampered_member_reads_back_invalid",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_migration_roundtrip_and_nonempty_downgrade_blocked",
  "tests/test_quant2_c09_coverage_expansion.py::test_c09_api_gates",
  "tests/test_quant2_business_db_upgrade_rehearsal.py::test_rehearsal_chain_static_no_pre0012_table_mutation",
  "tests/test_quant2_business_db_upgrade_rehearsal.py::test_rehearsal_switches_default_off",
  "tests/test_quant2_business_db_upgrade_rehearsal.py::test_rehearsal_script_nodes_and_head",
  "tests/test_quant2_business_db_upgrade_rehearsal.py::test_rehearsal_upgrade_0011_to_head_preserves_stock",
  "tests/test_quant2_business_db_upgrade_rehearsal.py::test_rehearsal_new_tables_empty_and_single_head",
  "tests/test_quant2_business_db_upgrade_rehearsal.py::test_rehearsal_sim_owner_refusal_no_half_migration",
  "tests/test_quant2_business_db_upgrade_rehearsal.py::test_rehearsal_nonempty_downgrade_blocked",
  "tests/test_quant2_business_db_upgrade_rehearsal.py::test_rehearsal_empty_downgrade_back_to_0011",
  "tests/test_quant2_business_db_upgrade_rehearsal.py::test_rehearsal_pg_upgrade_0011_to_head_preserves_stock",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_switch_defaults_off",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_real_manifest_all_hash_match_and_pending",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_parsed_counts_real_files",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_available_at_never_backfilled_to_claimed_publication",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_nyse_nasdaq_agreement_is_corroboration_only",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_hash_mismatch_fails_closed",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_missing_file_fails_closed",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_conflict_keeps_both_sides",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_no_provider_or_db_imports",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_szse_bse_agreement_is_corroboration_only",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_szse_available_at_never_backfilled",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_sse_blocked_official_not_retrieved_explicit",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_szse_official_url_passes_domain_gate_cninfo_corroborating_only",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_hkex_half_day_separate_from_full_day_closed",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_hkex_available_at_never_backfilled_and_not_verified",
  "tests/test_quant2_c10_calendar_evidence_intake.py::test_announcement_audit_formal_derived_from_actual_snapshot",
  "tests/test_quant2_stale_lock_recovery.py::test_stale_lock_threshold_default_1800",
  "tests/test_quant2_stale_lock_recovery.py::test_stale_sync_nav_lock_recovered_queue_continues",
  "tests/test_quant2_stale_lock_recovery.py::test_fresh_lock_rejected_batch_pauses_without_counting",
  "tests/test_quant2_stale_lock_recovery.py::test_recovery_only_same_job_type_and_disabled_threshold",
  "tests/test_quant2_c11_review_separation.py::test_c11_self_review_blocked_pending_no_review_row",
  "tests/test_quant2_c11_review_separation.py::test_c11_case_and_whitespace_variants_blocked",
  "tests/test_quant2_c11_review_separation.py::test_c11_missing_or_invalid_submitted_by_blocked",
  "tests/test_quant2_c11_review_separation.py::test_c11_invalid_reviewer_blocked",
  "tests/test_quant2_c11_review_separation.py::test_c11_distinct_reviewer_may_decide",
  "tests/test_quant2_c17_index_cross_source.py::test_c17_lineage_catalog_index_daily_unknowns",
  "tests/test_quant2_c17_index_cross_source.py::test_c17_seed_idempotent_and_pairs_unknown",
  "tests/test_quant2_c17_index_cross_source.py::test_c17_compare_exact_within_conflict_missing",
  "tests/test_quant2_c17_index_cross_source.py::test_c17_compare_missing_only_unresolved",
  "tests/test_quant2_c17_index_cross_source.py::test_c17_volume_amount_unresolved_until_units_verified",
  "tests/test_quant2_c17_index_cross_source.py::test_c17_agreement_never_verified_even_if_claimed_evidenced",
  "tests/test_quant2_c17_index_cross_source.py::test_c17_compare_input_contracts_fail_closed",
  "tests/test_quant2_c18_terms_lineage.py::test_c18_terms_check_recorded_no_upgrade",
  "tests/test_quant2_c18_terms_lineage.py::test_c18_seed_scope_exactly_three_index_daily",
  "tests/test_quant2_c18_terms_lineage.py::test_c18_pairs_unknown_after_seed_no_verified",
  "tests/test_quant2_c19_etf_cross_source.py::test_c19_lineage_catalog_etf_daily_unknowns",
  "tests/test_quant2_c19_etf_cross_source.py::test_c19_seed_idempotent_and_pair_unknown",
  "tests/test_quant2_c19_etf_cross_source.py::test_c19_compare_exact_within_conflict_missing",
  "tests/test_quant2_c19_etf_cross_source.py::test_c19_adjustment_basis_gate_blockers",
  "tests/test_quant2_c19_etf_cross_source.py::test_c19_volume_amount_unresolved_until_units_verified",
  "tests/test_quant2_c19_etf_cross_source.py::test_c19_compare_missing_only_unresolved",
  "tests/test_quant2_c19_etf_cross_source.py::test_c19_compare_input_contracts_fail_closed",
  "tests/test_quant2_c20_commodity_cross_source.py::test_c20_lineage_catalog_commodity_unknowns",
  "tests/test_quant2_c20_commodity_cross_source.py::test_c20_seed_idempotent_and_pair_unknown",
  "tests/test_quant2_c20_commodity_cross_source.py::test_c20_compare_exact_within_conflict_missing",
  "tests/test_quant2_c20_commodity_cross_source.py::test_c20_basis_gate_and_rollover_blockers",
  "tests/test_quant2_c20_commodity_cross_source.py::test_c20_volume_amount_open_interest_unresolved_until_verified",
  "tests/test_quant2_c20_commodity_cross_source.py::test_c20_compare_missing_only_unresolved",
  "tests/test_quant2_c20_commodity_cross_source.py::test_c20_compare_input_contracts_fail_closed",
  "tests/test_quant2_c21_exchange_official.py::test_c21_catalog_exchange_official_unknowns",
  "tests/test_quant2_c21_exchange_official.py::test_c21_dce_blocked_record_honest_no_sample",
  "tests/test_quant2_c21_exchange_official.py::test_c21_seed_idempotent_pairs_unknown",
  "tests/test_quant2_c21_exchange_official.py::test_c21_compare_sr_si_exact_sample_pending",
  "tests/test_quant2_c21_exchange_official.py::test_c21_compare_sc_volume_diff_retained_unresolved",
  "tests/test_quant2_c21_exchange_official.py::test_c21_business_seed_scope_is_c20_three_only",
  "tests/test_quant2_c22_exchange_seed_industry_stock.py::test_c22_catalog_sw_industry_unknowns",
  "tests/test_quant2_c22_exchange_seed_industry_stock.py::test_c22_stock_probe_records_honest",
  "tests/test_quant2_c22_exchange_seed_industry_stock.py::test_c22_seed_idempotent_pairs_unknown",
  "tests/test_quant2_c22_exchange_seed_industry_stock.py::test_c22_compare_stock_sina_tx_exact_pending",
  "tests/test_quant2_c22_exchange_seed_industry_stock.py::test_c22_compare_stock_sina_baostock_exact_pending",
  "tests/test_quant2_c22_exchange_seed_industry_stock.py::test_c22_business_seed_scope_is_four_official_only",
  "tests/test_quant2_c23_sw_stock_seed.py::test_c23_catalog_unchanged_26",
  "tests/test_quant2_c23_sw_stock_seed.py::test_c23_seed_records_unknowns",
  "tests/test_quant2_c23_sw_stock_seed.py::test_c23_excluded_records_stay_catalog_only",
  "tests/test_quant2_c23_sw_stock_seed.py::test_c23_seed_idempotent_pairs_unknown",
  "tests/test_quant2_c23_sw_stock_seed.py::test_c23_probe_honesty_l2_empty_dividend_secondary",
  "tests/test_quant2_c23_sw_stock_seed.py::test_c23_business_seed_scope_is_sixteen",
  "tests/test_quant2_c24_corp_nav_factor_seed.py::test_c24_catalog_unchanged_26",
  "tests/test_quant2_c24_corp_nav_factor_seed.py::test_c24_seed_records_unknowns",
  "tests/test_quant2_c24_corp_nav_factor_seed.py::test_c24_excluded_records_stay_catalog_only",
  "tests/test_quant2_c24_corp_nav_factor_seed.py::test_c24_seed_idempotent_pairs_unknown",
  "tests/test_quant2_c24_corp_nav_factor_seed.py::test_c24_probe_honesty_secondary_and_republication",
  "tests/test_quant2_c24_corp_nav_factor_seed.py::test_c24_business_seed_scope_is_twenty_three",
  "tests/test_quant2_c25_nav_no_page_exhaust.py::test_c25_no_nav_page_exhausts_after_one_attempt",
  "tests/test_quant2_c25_nav_no_page_exhaust.py::test_c25_transient_failure_rotates_and_retries_to_cap",
  "tests/test_quant2_c25_nav_no_page_exhaust.py::test_c25_preexisting_attempts1_exhausts_on_next_no_page_failure",
  "tests/test_quant2_c25_nav_no_page_exhaust.py::test_c25_exhausted_enqueue_default_skip_include_failed_requeues",
  "tests/test_quant2_c25_nav_no_page_exhaust.py::test_c25_success_path_unchanged",
  "tests/test_quant2_c25_nav_no_page_exhaust.py::test_c25_classification_single_source_of_truth",
  "tests/test_quant2_c25_nav_no_page_exhaust.py::test_c25_no_page_spike_zero_success_trips_pause_latch",
  "tests/test_quant2_c27_stock_three_source.py::test_c27_all_agree_caps_at_pending",
  "tests/test_quant2_c27_stock_three_source.py::test_c27_one_conflict_pair_not_outvoted",
  "tests/test_quant2_c27_stock_three_source.py::test_c27_missing_source_pair_unresolved_not_two_source",
  "tests/test_quant2_c27_stock_three_source.py::test_c27_missing_dates_unresolved",
  "tests/test_quant2_c27_stock_three_source.py::test_c27_forged_verified_pair_rejected",
  "tests/test_quant2_c27_stock_three_source.py::test_c27_input_contract_fail_closed",
  "tests/test_quant2_c27_stock_three_source.py::test_c27_catalog_unchanged_stock_sources_seeded_prior",
  "tests/test_quant2_c28_etf_expansion.py::test_c28_all_agree_caps_at_pending",
  "tests/test_quant2_c28_etf_expansion.py::test_c28_one_conflict_subject_not_masked",
  "tests/test_quant2_c28_etf_expansion.py::test_c28_blocked_subject_unresolved_not_dropped",
  "tests/test_quant2_c28_etf_expansion.py::test_c28_missing_dates_unresolved",
  "tests/test_quant2_c28_etf_expansion.py::test_c28_forged_verified_pair_rejected",
  "tests/test_quant2_c28_etf_expansion.py::test_c28_input_contract_fail_closed",
  "tests/test_quant2_c28_etf_expansion.py::test_c28_catalog_unchanged_etf_pair_registered",
  "tests/test_quant2_c29_nav_second_source.py::test_c29_all_agree_caps_at_pending",
  "tests/test_quant2_c29_nav_second_source.py::test_c29_float_representation_diff_never_exact",
  "tests/test_quant2_c29_nav_second_source.py::test_c29_conflict_and_missing_unresolved",
  "tests/test_quant2_c29_nav_second_source.py::test_c29_batch_blocked_subjects_not_dropped",
  "tests/test_quant2_c29_nav_second_source.py::test_c29_forged_verified_pair_rejected",
  "tests/test_quant2_c29_nav_second_source.py::test_c29_input_contract_fail_closed",
  "tests/test_quant2_c29_nav_second_source.py::test_c29_catalog_unchanged_nav_sources_registered",
  "tests/test_quant2_c30_index_expansion.py::test_c30_all_agree_caps_at_pending",
  "tests/test_quant2_c30_index_expansion.py::test_c30_within_tolerance_never_exact",
  "tests/test_quant2_c30_index_expansion.py::test_c30_conflict_not_masked_by_agreeing_subjects",
  "tests/test_quant2_c30_index_expansion.py::test_c30_blocked_subject_not_dropped",
  "tests/test_quant2_c30_index_expansion.py::test_c30_missing_day_unresolved",
  "tests/test_quant2_c30_index_expansion.py::test_c30_forged_verified_and_wrong_publisher_rejected",
  "tests/test_quant2_c30_index_expansion.py::test_c30_input_contract_fail_closed_and_catalog",
  "tests/test_quant2_c31_commodity_expansion.py::test_c31_all_agree_caps_at_pending",
  "tests/test_quant2_c31_commodity_expansion.py::test_c31_within_tick_tolerance_never_exact",
  "tests/test_quant2_c31_commodity_expansion.py::test_c31_conflict_not_masked_by_agreeing_subjects",
  "tests/test_quant2_c31_commodity_expansion.py::test_c31_blocked_subject_not_dropped",
  "tests/test_quant2_c31_commodity_expansion.py::test_c31_missing_day_unresolved",
  "tests/test_quant2_c31_commodity_expansion.py::test_c31_forged_verified_and_wrong_official_rejected",
  "tests/test_quant2_c31_commodity_expansion.py::test_c31_input_contract_fail_closed_and_catalog",
  "tests/test_quant2_c32_etf_tx_sina.py::test_c32_all_agree_caps_at_pending",
  "tests/test_quant2_c32_etf_tx_sina.py::test_c32_within_tolerance_never_exact",
  "tests/test_quant2_c32_etf_tx_sina.py::test_c32_conflict_not_masked_by_agreeing_subjects",
  "tests/test_quant2_c32_etf_tx_sina.py::test_c32_blocked_subject_not_dropped",
  "tests/test_quant2_c32_etf_tx_sina.py::test_c32_missing_dates_unresolved",
  "tests/test_quant2_c32_etf_tx_sina.py::test_c32_forged_verified_and_eastmoney_pair_rejected",
  "tests/test_quant2_c32_etf_tx_sina.py::test_c32_input_contract_fail_closed_and_catalog",
  "tests/test_quant2_c33_nav_enqueue_order.py::test_c33_money_fund_type_deferred_last",
  "tests/test_quant2_c33_nav_enqueue_order.py::test_c33_backend_name_deferred_and_null_fields_ordinary",
  "tests/test_quant2_c33_nav_enqueue_order.py::test_c33_ordinary_code_order_deferred_group_code_order",
  "tests/test_quant2_c33_nav_enqueue_order.py::test_c33_p1_holdings_first_even_if_deferred_or_late_code",
  "tests/test_quant2_c33_nav_enqueue_order.py::test_c33_deferred_not_excluded_when_limit_sufficient",
  "tests/test_quant2_c33_nav_enqueue_order.py::test_c33_cmd_enqueue_composition_and_remaining",
  "tests/test_quant2_c33_nav_enqueue_order.py::test_c33_exhausted_skip_unchanged_by_ordering",
  "tests/test_quant2_c34_stock_multi_subject.py::test_c34_all_agree_caps_at_pending",
  "tests/test_quant2_c34_stock_multi_subject.py::test_c34_conflict_not_masked_by_agreeing_subject",
  "tests/test_quant2_c34_stock_multi_subject.py::test_c34_blocked_subject_not_dropped",
  "tests/test_quant2_c34_stock_multi_subject.py::test_c34_unresolved_subject_propagates",
  "tests/test_quant2_c34_stock_multi_subject.py::test_c34_forged_or_mismatched_summary_rejected",
  "tests/test_quant2_c34_stock_multi_subject.py::test_c34_input_contract_fail_closed",
  "tests/test_quant2_c34_stock_multi_subject.py::test_c34_catalog_unchanged_stock_sources_seeded_prior",
  "tests/test_quant2_c35_dividend_dual_view.py::test_c35_all_agree_caps_at_pending",
  "tests/test_quant2_c35_dividend_dual_view.py::test_c35_rounding_within_tolerance_never_exact",
  "tests/test_quant2_c35_dividend_dual_view.py::test_c35_conflict_and_record_date_conflict",
  "tests/test_quant2_c35_dividend_dual_view.py::test_c35_blank_vs_zero_and_missing_event_unresolved",
  "tests/test_quant2_c35_dividend_dual_view.py::test_c35_batch_missing_subject_not_dropped",
  "tests/test_quant2_c35_dividend_dual_view.py::test_c35_input_contract_fail_closed",
  "tests/test_quant2_c35_dividend_dual_view.py::test_c35_catalog_unchanged_dividend_pair_registered",
  "tests/test_quant2_c36_parallel_expansion.py::test_c36_index_new_subjects_cap_at_pending",
  "tests/test_quant2_c36_parallel_expansion.py::test_c36_within_tolerance_never_exact",
  "tests/test_quant2_c36_parallel_expansion.py::test_c36_conflict_not_masked_by_agreeing_subjects",
  "tests/test_quant2_c36_parallel_expansion.py::test_c36_commodity_blocked_domain_unresolved",
  "tests/test_quant2_c36_parallel_expansion.py::test_c36_stock_blocked_domain_unresolved",
  "tests/test_quant2_c36_parallel_expansion.py::test_c36_forged_verified_and_wrong_publisher_rejected",
  "tests/test_quant2_c36_parallel_expansion.py::test_c36_input_contract_fail_closed_and_catalog",
  "tests/test_quant2_product_nav.py::test_product_nav_switch_off_403_and_status",
  "tests/test_quant2_product_nav.py::test_product_nav_empty_db_honest",
  "tests/test_quant2_product_nav.py::test_product_nav_coverage_counts",
  "tests/test_quant2_product_nav.py::test_product_nav_screening_metrics_and_score",
  "tests/test_quant2_product_nav.py::test_product_nav_fund_detail_and_missing",
  "tests/test_quant2_product_nav.py::test_product_nav_allocation_from_real_nav",
  "tests/test_quant2_product_nav.py::test_product_nav_simulation_from_real_nav",
  "tests/test_quant2_product_nav.py::test_product_nav_recommendation_always_no_action",
  "tests/test_quant2_product_nav.py::test_sim_confirm_from_real_nav",
  "tests/test_quant2_product_nav.py::test_product_nav_screening_filters_facets_pagination",
  "tests/test_quant2_product_nav.py::test_product_nav_detail_chart_drawdown_downsample",
  "tests/test_quant2_product_nav.py::test_product_nav_basket_allocation_restricted",
  "tests/test_quant2_product_nav.py::test_product_nav_script_nodes_and_count",
  "tests/test_quant2_product_nav.py::test_product_nav_ondemand_single_fund_not_stored",
  "tests/test_quant2_product_nav.py::test_product_nav_ondemand_errors_and_limiter",
  "tests/test_quant2_product_nav.py::test_product_nav_audit_regressions",
  "tests/test_quant2_product_nav.py::test_product_nav_pool_cache_invalidation",
  "tests/test_quant2_product_nav.py::test_product_nav_audit_regressions_round2"
)
$script:NodesFile = Join-Path $script:HelperDir "required_nodes.txt"
Set-Content -Path $script:NodesFile -Encoding ASCII `
  -Value $script:RequiredNodes

function Assert-ScriptSyntax {
  $tokens = $null
  $errors = @()
  [void][System.Management.Automation.Language.Parser]::ParseFile(
    $PSCommandPath, [ref]$tokens, [ref]$errors)
  Log-Line ("powershell_version=" + $PSVersionTable.PSVersion.ToString())
  Log-Line ("script_syntax_errors=" + @($errors).Count)
  foreach ($e in $errors) { Log-Line ("syntax: " + $e.Message) }
  Assert-True (@($errors).Count -eq 0) "PowerShell Parser reports 0 syntax errors"
}

function Test-CandidatePath($Rel) {
  # Whitelist patterns over TRACKED paths of the locked commit only.
  if ($Rel -match '^backend/app/.+\.py$') { return $true }
  if ($Rel -match '^backend/alembic/.+\.py$') { return $true }
  if ($Rel -eq "backend/alembic/script.py.mako") { return $true }
  if ($Rel -match '^backend/tests/.+\.py$') { return $true }
  if ($Rel -eq "backend/scripts/nav_batch_controlled.py") { return $true }
  if ($Rel -match '^docs/quant/d02/evidence/.+\.txt$') { return $true }
  if ($Rel -eq "docs/quant/d02/D02-B-C02-R1-EVIDENCE-INDEX.md") { return $true }
  foreach ($entry in $script:FrozenSpec) {
    if ($Rel -eq @($entry -split "\|")[1]) { return $true }
  }
  if ($Rel -match '^frontend/src/modules/quant/.+\.(vue|ts|css)$') { return $true }
  if ($Rel -eq "frontend/tests/quant-gate.runtime.test.mjs") { return $true }
  if ($Rel -in @("quant/server.py", "compose.quant.yml")) { return $true }
  if ($Rel -in @("backend/Dockerfile", "backend/requirements.txt",
                 "backend/requirements-dev.txt", "backend/alembic.ini",
                 "backend/pyproject.toml",
                 "docs/quant/d02/D02-B06-Docker-PG-Acceptance.ps1",
                 "docs/quant/d02/D02-B-C01-Docker-PG-Acceptance.ps1",
                      "backend/tests/test_quant2_d02bc02_calendar.py",
                      "backend/tests/test_quant2_d02bc02_r1_calendar.py",
                      "docs/quant/d02/D02-B-C02-R1-EVIDENCE-INDEX.md",
                      "docs/quant/d02/evidence/bse-2026-notice-200027428.txt",
                      "docs/quant/d02/evidence/nasdaq-2026-holiday-schedule.txt",
                      "docs/quant/d02/evidence/nyse-hours-calendars-observed.txt",
                      "docs/quant/d02/evidence/nyse-2026-holiday-schedule-transcription.txt",
    "docs/quant/d02/evidence/szse-2026-notice-2025-481.txt",
    "docs/quant/d02/evidence/hkex-2026-ct-075-25.txt",
                      "backend/app/quant2/services/calendar_governance_service.py",
                      "docs/quant/d02/D02-B-C02-Docker-PG-Acceptance.ps1",
                 "docs/quant/d02/D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1",
                 "docs/quant/d02/D02-B-C02-R2A-R1-P1-Business-DB-Verify-SelfTest.ps1",
                 "docs/quant/d02/D02-B-C02-W1-Acceptance-Entry.ps1")) {
    return $true
  }
  return $false
}

function Copy-LfNormalized($Src, $Dst) {
  # Copy with CRLF/CR normalized to LF so hashes are identical on
  # Windows checkout, in the image, and in the mounted tests tree.
  $bytes = [IO.File]::ReadAllBytes($Src)
  $out = New-Object System.Collections.Generic.List[byte]
  for ($i = 0; $i -lt $bytes.Length; $i++) {
    if ($bytes[$i] -eq 13) {
      if (($i + 1) -lt $bytes.Length -and $bytes[$i + 1] -eq 10) { $i++ }
      $out.Add(10)
    } else {
      $out.Add($bytes[$i])
    }
  }
  New-Item -ItemType Directory -Force -Path (Split-Path $Dst) | Out-Null
  [IO.File]::WriteAllBytes($Dst, $out.ToArray())
}

function Build-Manifest {
  # P0-01: whitelist = tracked files of the LOCKED commit via
  # git ls-tree. The local tree is never recursively scanned as a
  # trusted source, so an untracked file cannot enter the candidate.
  $tree = Invoke-Native "git ls-tree locked candidate" "git" @(
    "-C", $ProjectDir, "ls-tree", "-r", "--name-only", $ExpectedGitSha)
  $tracked = @($tree.StdOut -split "`r?`n" | Where-Object { $_ -ne "" })
  Assert-True (@($tracked).Count -ge 60) "locked commit tracked file set is non-trivial"
  # Untracked Python under candidate roots is an injection risk and
  # fails preflight; other local files (.bak/.dump/local compose)
  # are ignored, never copied, and never deleted.
  $untracked = Invoke-Native "git untracked scan" "git" @(
    "-C", $ProjectDir, "status", "--porcelain",
    "--untracked-files=all")
  foreach ($line in ($untracked.StdOut -split "`r?`n")) {
    if ($line -notmatch '^\?\? ') { continue }
    $rel = $line.Substring(3).Trim().Replace([string][char]92, "/")
    if ($rel -match '^backend/(app|alembic|tests)/.+\.py$') {
      throw ("ASSERT FAILED: untracked Python file under candidate " +
        "roots must not enter the candidate: " + $rel)
    }
  }
  Log-Line "ASSERT PASS: no untracked Python under candidate roots"
  $lines = @()
  foreach ($rel in (@($tracked | Sort-Object))) {
    if (-not (Test-CandidatePath $rel)) { continue }
    $p = Join-Path $ProjectDir $rel
    Assert-True (Test-Path $p) ("tracked candidate file exists " + $rel)
    $h = Get-LfSha256 $p
    $lines += ($h + "  " + $rel)
  }
  # Acceptance helpers are generated this run and part of the manifest.
  foreach ($helper in @("identity.py", "verify_manifest.py",
                        "check_junit.py", "run_required_pytest.py",
                        "required_nodes.txt")) {
    $hp = Join-Path $script:HelperDir $helper
    $hh = (Get-FileHash $hp -Algorithm SHA256).Hash.ToLower()
    $lines += ($hh + "  acceptance/" + $helper)
  }
  foreach ($must in @("backend/alembic/env.py",
                      "backend/tests/conftest.py",
                      "backend/tests/test_quant2_d02b01_index.py",
                      "backend/tests/test_quant2_d02b03_stock.py",
                      "backend/tests/test_quant2_d02b02_r1.py",
                      "backend/tests/test_quant2_d02b02_r11.py",
                      "backend/tests/test_quant2_d02b02_r11p1.py",
                      "backend/alembic/versions/0019_quant2_d02b01_index.py",
                      "backend/alembic/versions/0020_quant2_d02b02_etf.py",
                      "backend/alembic/versions/0021_quant2_d02b02_r1.py",
                      "backend/tests/test_quant2_d02b06_quality.py",
                      "backend/tests/test_quant2_d02b06_r1_quality.py",
                      "backend/tests/test_quant2_d02b06_r2_quality.py",
                      "backend/tests/test_quant2_d02b06_r3_quality.py",
                      "backend/tests/test_quant2_d02b06_r3p1_quality.py",
                      "backend/tests/test_quant2_d02b06_r3p2_quality.py",
                      "backend/alembic/versions/0024_quant2_d02b05_cross_source.py",
                      "backend/tests/test_quant2_d02b05_cross_source.py",
                      "backend/alembic/versions/0025_quant2_d02b06_quality.py",
                      "backend/alembic/versions/0026_quant2_c02_r5_fund_policy.py",
                      "backend/tests/test_quant2_d02bc02_r5_fund_policy.py",
                      "backend/alembic/versions/0028_quant2_s09_sim_ledger.py",
                      "backend/alembic/versions/0029_quant2_s09_sim_owner.py",
                      "backend/alembic/versions/0030_quant2_c07_c08_industry_commodity.py",
                      "backend/app/quant2/services/industry_commodity_service.py",
                      "backend/tests/test_quant2_c07_c08_industry_commodity.py",
                      "backend/tests/test_quant2_c05_etf_tracking.py",
                      "backend/tests/test_quant2_c05_c08_audit_regression.py",
                      "backend/app/quant2/services/system_acceptance_service.py",
                      "backend/tests/test_quant2_s10_system_acceptance.py",
                      "backend/alembic/versions/0031_quant2_c06_corp_evidence.py",
                      "backend/alembic/versions/0032_quant2_c09_coverage.py",
                      "backend/app/quant2/services/coverage_expansion_service.py",
                      "backend/app/quant2/api/coverage_routes.py",
                      "backend/tests/test_quant2_c09_coverage_expansion.py",
                      "backend/app/quant2/services/corp_action_evidence_service.py",
                      "backend/tests/test_quant2_c06_corp_action_evidence.py",
                      "backend/app/quant2/services/etf_foundation_service.py",
                      "backend/app/quant2/api/etf_routes.py",
                      "backend/app/config.py",
                      "backend/tests/test_quant2_c04_observation_log.py",
                      "backend/tests/test_quant2_c04_observation_wiring.py",
                      "backend/tests/test_quant2_s09_sim_ledger.py",
                      "backend/pyproject.toml",
                      "backend/requirements-dev.txt",
                      "backend/alembic/script.py.mako",
                      "backend/Dockerfile",
                      "backend/tests/test_quant2_d02b04_r3_frozen_integrity.py",
                      "backend/tests/test_quant2_d02b05_r1.py",
                      "backend/tests/test_quant2_d02b05_r2.py",
                      "backend/tests/test_quant2_d02b05_r3.py",
                      "docs/quant/s02-4/A02-PIT-DATA-SPEC.md",
                      "docs/quant/s02-4/A02-DATA-DICTIONARY.md",
                      "docs/quant/s02-4/A02-DATA-FOUNDATION-DESIGN.md",
                      "docs/quant/s02-4/A02-ACCEPTANCE-CRITERIA.md",
                      "docs/quant/s02-4/A02-DATA-SOURCE-MATRIX.md",
                      "docs/quant/s02-4/A02-FINAL-REVIEW-R1.2.md",
                      "docs/quant/d02/D02-B06-Docker-PG-Acceptance.ps1",
                      "backend/tests/test_quant2_d02bc01_research_gate.py",
                      "backend/tests/test_quant2_d02bc01_r1_gate.py",
                      "backend/tests/test_quant2_d02bc01_r1p1_gate.py",
                      "backend/tests/test_quant2_d02bc01_r1p2_gate.py",
                      "frontend/src/modules/quant/gate.ts",
                      "frontend/src/modules/quant/QuantLab.vue",
                      "frontend/tests/quant-gate.runtime.test.mjs",
                      "quant/server.py",
                      "compose.quant.yml",
                      "docs/quant/d02/D02-B-C01-Docker-PG-Acceptance.ps1",
                      "backend/tests/test_quant2_d02bc02_calendar.py",
                      "backend/tests/test_quant2_d02bc02_r1_calendar.py",
                      "backend/tests/test_quant2_d02bc02_r1p1_calendar.py",
                      "backend/tests/test_quant2_d02bc02_r2a_calendar.py",
                      "backend/tests/test_quant2_d02bc02_r2ar1_calendar.py",
                      "backend/tests/test_quant2_d02bc02_r2ar1p1_calendar.py",
                      "backend/tests/test_quant2_d02bc02_r2ar1p2_calendar.py",
                      "backend/tests/test_quant2_d02bc02_r2ar1p21_calendar.py",
                      "backend/tests/test_quant2_d02bc02_r2ar1p22_calendar.py",
                      "docs/quant/d02/D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1",
                      "docs/quant/d02/D02-B-C02-R2A-R1-P1-Business-DB-Verify-SelfTest.ps1",
                      "docs/quant/d02/D02-B-C02-W1-Acceptance-Entry.ps1",
                      "docs/quant/d02/D02-B-C02-R1-EVIDENCE-INDEX.md",
                      "docs/quant/d02/evidence/bse-2026-notice-200027428.txt",
                      "docs/quant/d02/evidence/nasdaq-2026-holiday-schedule.txt",
                      "docs/quant/d02/evidence/nyse-hours-calendars-observed.txt",
                      "docs/quant/d02/evidence/nyse-2026-holiday-schedule-transcription.txt",
    "docs/quant/d02/evidence/szse-2026-notice-2025-481.txt",
    "docs/quant/d02/evidence/hkex-2026-ct-075-25.txt",
                      "backend/app/quant2/services/calendar_governance_service.py",
                      "docs/quant/d02/D02-B-C02-Docker-PG-Acceptance.ps1",
                 "docs/quant/d02/D02-B-C02-R2A-R1-P1-Business-DB-Verify-SelfTest.ps1")) {
    $found = $false
    foreach ($line in $lines) {
      if ($line.EndsWith("  " + $must)) { $found = $true }
    }
    Assert-True $found ("manifest contains tracked " + $must)
  }
  Assert-True (@($lines).Count -ge 60) "manifest covers >=60 files"
  $script:ManifestFile = Join-Path $ControlDir "manifest.txt"
  Set-Content -Path $script:ManifestFile -Encoding ASCII -Value $lines
  $script:ManifestHash = (Get-FileHash $script:ManifestFile `
    -Algorithm SHA256).Hash.ToLower()
  Log-Line ("manifest_files=" + @($lines).Count +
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

function Get-LfSha256($Path) {
  $bytes = [IO.File]::ReadAllBytes($Path)
  $out = New-Object System.Collections.Generic.List[byte]
  for ($i = 0; $i -lt $bytes.Length; $i++) {
    if ($bytes[$i] -eq 13) {
      if (($i + 1) -lt $bytes.Length -and $bytes[$i + 1] -eq 10) { $i++ }
      $out.Add(10)
    } else {
      $out.Add($bytes[$i])
    }
  }
  $sha = [Security.Cryptography.SHA256]::Create()
  try {
    $digest = $sha.ComputeHash($out.ToArray())
  } finally {
    $sha.Dispose()
  }
  return (($digest | ForEach-Object { $_.ToString("x2") }) -join "")
}


function Get-RawSha256($Path) {
  return (Get-FileHash $Path -Algorithm SHA256).Hash.ToLower()
}
function Export-GitBlobBinary($Rel, $Dst) {
  # Binary-safe Git blob export for PS 5.1: stdout is copied as a
  # raw byte stream (BaseStream.CopyTo) straight to the file.
  # Shell redirection and text pipelines are forbidden here: PS 5.1
  # would re-encode (UTF-16LE / CRLF) and corrupt the raw bytes.
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = "git"
  $psi.Arguments = "-C " + (Quote-Arg $ProjectDir) +
    " cat-file blob " + (Quote-Arg ($ExpectedGitSha + ":" + $Rel))
  $psi.UseShellExecute = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $proc = New-Object System.Diagnostics.Process
  $proc.StartInfo = $psi
  [void]$proc.Start()
  $errTask = $proc.StandardError.ReadToEndAsync()
  $fs = [IO.File]::Create($Dst)
  try {
    $proc.StandardOutput.BaseStream.CopyTo($fs)
  } finally {
    $fs.Dispose()
  }
  $proc.WaitForExit()
  $errText = $errTask.Result
  if ($proc.ExitCode -ne 0) {
    throw ("ASSERT FAILED: git cat-file blob " + $Rel +
      " exit=" + $proc.ExitCode + " " + (Protect-Text $errText))
  }
  Log-Line ("ASSERT PASS: binary git blob exported " + $Rel)
}
function New-FrozenContext {
  # Controlled frozen context OUTSIDE the work tree, extracted from
  # the locked commit only. Three-way agreement is required for
  # every file: frozen expected raw SHA256 == controlled-copy raw
  # SHA256 == candidate-manifest hash; and the working-tree copy
  # must differ from the blob ONLY by CRLF conversion (its
  # LF-normalized hash must equal the expected raw hash). Any
  # other difference, a missing file, or a blob/hash mismatch
  # blocks acceptance. Nothing is normalized into compliance:
  # the mounted copy is the verbatim blob bytes.
  $ctx = Join-Path $ControlDir "frozen-ctx"
  $script:FrozenCtx = $ctx
  New-Item -ItemType Directory -Force -Path $ctx | Out-Null
  Assert-True (-not $ctx.StartsWith($ProjectDir,
    [System.StringComparison]::OrdinalIgnoreCase)) `
    "frozen context is outside the Git work tree"
  $manifest = @{}
  foreach ($line in Get-Content $script:ManifestFile) {
    $parts = @($line -split "  ", 2)
    if (@($parts).Count -eq 2) { $manifest[$parts[1]] = $parts[0] }
  }
  foreach ($entry in $script:FrozenSpec) {
    $f = @($entry -split "\|")
    $name = $f[0]; $rel = $f[1]; $want = $f[2]
    Assert-True ($manifest.ContainsKey($rel)) `
      ("manifest contains frozen file " + $rel)
    Assert-True ($manifest[$rel] -eq $want) `
      ("manifest hash equals frozen raw SHA256 " + $rel)
    $work = Join-Path $ProjectDir $rel
    Assert-True (Test-Path $work) ("frozen working-tree file exists " + $rel)
    $workLf = Get-LfSha256 $work
    Assert-True ($workLf -eq $want) `
      ("working-tree frozen file differs only by CRLF " + $rel)
    $dst = Join-Path $ctx $name
    Export-GitBlobBinary $rel $dst
    Assert-True (Test-Path $dst) ("controlled frozen copy exists " + $name)
    $raw = Get-RawSha256 $dst
    Log-Line ("frozen " + $name + " raw_sha256=" + $raw +
      " worktree_lf_sha256=" + $workLf)
    Assert-True ($raw -eq $want) `
      ("controlled frozen copy raw SHA256 matches freeze record " + $name)
  }
  $actual = @(Get-ChildItem $ctx -File | ForEach-Object { $_.Name })
  Assert-True (@($actual).Count -eq 6) `
    "controlled frozen context contains exactly 6 files"
  Log-Line "ASSERT PASS: frozen spec raw SHA256 6/6 from locked Git blobs"
}

function New-EvidenceContext {
  # R1-P1 P0-02: frontend / worker / compose / acceptance-script
  # sources enter a controlled evidence context OUTSIDE the work
  # tree, copied ONLY from manifest entries (locked-commit tracked
  # files), LF-normalized, hash-verified against the manifest, and
  # mounted read-only. The project tree is never mounted directly,
  # so an untracked or modified host file cannot be read by tests.
  $ctx = Join-Path $ControlDir "evidence-ctx"
  $script:EvidenceCtx = $ctx
  New-Item -ItemType Directory -Force -Path $ctx | Out-Null
  Assert-True (-not $ctx.StartsWith($ProjectDir,
    [System.StringComparison]::OrdinalIgnoreCase)) `
    "evidence context is outside the Git work tree"
  $expected = @()
  foreach ($line in Get-Content $script:ManifestFile) {
    $parts = @($line -split "  ", 2)
    $rel = $parts[1]
    $isEvidence = $rel.StartsWith("frontend/src/modules/quant/") -or
      $rel.StartsWith("frontend/tests/") -or
      ($rel -in @("quant/server.py", "compose.quant.yml",
                  "docs/quant/d02/D02-B06-Docker-PG-Acceptance.ps1",
                  "docs/quant/d02/D02-B-C01-Docker-PG-Acceptance.ps1",
                  "docs/quant/d02/D02-B-C02-Docker-PG-Acceptance.ps1"))
    if (-not $isEvidence) { continue }
    $dst = Join-Path $ctx $rel
    Copy-LfNormalized (Join-Path $ProjectDir $rel) $dst
    $ch = (Get-FileHash $dst -Algorithm SHA256).Hash.ToLower()
    Assert-True ($ch -eq $parts[0]) `
      ("evidence context hash matches manifest " + $rel)
    $expected += $rel
  }
  foreach ($must in @("frontend/src/modules/quant/gate.ts",
                      "frontend/src/modules/quant/QuantLab.vue",
                      "frontend/tests/quant-gate.runtime.test.mjs",
                      "quant/server.py", "compose.quant.yml",
                      "docs/quant/d02/D02-B06-Docker-PG-Acceptance.ps1",
                      "docs/quant/d02/D02-B-C01-Docker-PG-Acceptance.ps1",
                      "docs/quant/d02/D02-B-C02-Docker-PG-Acceptance.ps1")) {
    Assert-True ($expected -contains $must) `
      ("evidence context contains " + $must)
  }
  $actual = @(Get-ChildItem $ctx -Recurse -File | ForEach-Object {
    $_.FullName.Substring($ctx.Length + 1).Replace([string][char]92, "/") })
  Assert-True ((@($actual | Sort-Object) -join "`n") -eq `
    (@($expected | Sort-Object) -join "`n")) `
    "evidence context file set exactly equals manifest evidence files"
  Log-Line ("evidence_context_files=" + @($actual).Count)
  $script:FrontendMount = (Join-Path $ctx "frontend/src/modules/quant") +
    ":/accept-frontend-quant:ro"
  $script:FrontendTestsMount = (Join-Path $ctx "frontend/tests") +
    ":/accept-frontend-tests:ro"
  $script:WorkerMount = (Join-Path $ctx "quant/server.py") +
    ":/accept-worker/server.py:ro"
  $script:ComposeMount = (Join-Path $ctx "compose.quant.yml") +
    ":/accept-compose.yml:ro"
  $script:ScriptMount = (Join-Path $ctx `
    "docs/quant/d02/D02-B-C01-Docker-PG-Acceptance.ps1") +
    ":/accept-script/D02-B-C01-Docker-PG-Acceptance.ps1:ro"
  $script:B06ScriptMount = (Join-Path $ctx `
    "docs/quant/d02/D02-B06-Docker-PG-Acceptance.ps1") +
    ":/accept-script/D02-B06-Docker-PG-Acceptance.ps1:ro"
  $script:C02ScriptMount = (Join-Path $ctx `
    "docs/quant/d02/D02-B-C02-Docker-PG-Acceptance.ps1") +
    ":/accept-script/D02-B-C02-Docker-PG-Acceptance.ps1:ro"
}

function New-C02EvidenceContext {
  # R1-P1 P0-01 + R2a-R1-P1 + W1: ten C02 evidence/script files enter a
  # controlled, read-only context OUTSIDE the Git work tree,
  # collected ONLY as binary blobs from the locked candidate
  # commit, each verified against the candidate manifest SHA256,
  # with an exact ten-file set. Mounted read-only into pytest;
  # tests locate it via D02BC02_EVIDENCE_DIR and fail closed in
  # Docker mode when env/mount is missing (never host tree).
  $ctx = Join-Path $ControlDir "c02-evidence-ctx"
  $script:C02EvidenceCtx = $ctx
  New-Item -ItemType Directory -Force -Path $ctx | Out-Null
  Assert-True (-not $ctx.StartsWith($ProjectDir,
    [System.StringComparison]::OrdinalIgnoreCase)) `
    "c02 evidence context is outside the Git work tree"
  $manifest = @{}
  foreach ($line in Get-Content $script:ManifestFile) {
    $parts = @($line -split "  ", 2)
    if (@($parts).Count -eq 2) { $manifest[$parts[1]] = $parts[0] }
  }
  $files = @(
    "docs/quant/d02/D02-B-C02-R1-EVIDENCE-INDEX.md",
    "docs/quant/d02/evidence/bse-2026-notice-200027428.txt",
    "docs/quant/d02/evidence/nasdaq-2026-holiday-schedule.txt",
    "docs/quant/d02/evidence/nyse-hours-calendars-observed.txt",
    "docs/quant/d02/evidence/nyse-2026-holiday-schedule-transcription.txt",
    "docs/quant/d02/evidence/szse-2026-notice-2025-481.txt",
    "docs/quant/d02/evidence/hkex-2026-ct-075-25.txt",
    "docs/quant/d02/D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1",
    "docs/quant/d02/D02-B-C02-R2A-R1-P1-Business-DB-Verify-SelfTest.ps1",
    "docs/quant/d02/D02-B-C02-W1-Acceptance-Entry.ps1")
  foreach ($rel in $files) {
    Assert-True ($manifest.ContainsKey($rel)) `
      ("manifest contains c02 evidence file " + $rel)
    $dst = Join-Path $ctx $rel.Substring("docs/quant/d02/".Length)
    New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
    Export-GitBlobBinary $rel $dst
    $ch = Get-LfSha256 $dst
    Assert-True ($ch -eq $manifest[$rel]) `
      ("c02 evidence context hash matches manifest " + $rel)
  }
  $actual = @(Get-ChildItem $ctx -Recurse -File | ForEach-Object {
    $_.FullName.Substring($ctx.Length + 1).Replace([string][char]92, "/") })
  $expectedSet = @("D02-B-C02-R1-EVIDENCE-INDEX.md",
    "evidence/bse-2026-notice-200027428.txt",
    "evidence/nasdaq-2026-holiday-schedule.txt",
    "evidence/nyse-hours-calendars-observed.txt",
    "evidence/nyse-2026-holiday-schedule-transcription.txt",
    "evidence/szse-2026-notice-2025-481.txt",
    "evidence/hkex-2026-ct-075-25.txt",
    "D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1",
    "D02-B-C02-R2A-R1-P1-Business-DB-Verify-SelfTest.ps1",
    "D02-B-C02-W1-Acceptance-Entry.ps1")
  Assert-True ((@($actual | Sort-Object) -join "`n") -eq `
    (@($expectedSet | Sort-Object) -join "`n")) `
    "c02 evidence context file set exactly equals the ten manifest evidence files"
  Log-Line ("c02_evidence_context_files=" + @($actual).Count)
  $script:C02EvidenceMount = $ctx + ":/accept-c02-evidence:ro"
}

function Assert-CandidateLock {
  # Exact candidate lock: Git SHA + Alembic head + LF script SHA256.
  # Missing or malformed expectations fail closed in both modes.
  Assert-True ($ExpectedGitSha -match '^[0-9a-fA-F]{40}$') "ExpectedGitSha is a full 40-hex commit SHA"
  Assert-True ($ExpectedScriptSha256 -match '^[0-9a-fA-F]{64}$') "ExpectedScriptSha256 is a full 64-hex SHA256"
  Assert-True ($ExpectedHead -eq "0032_quant2_c09_cov") "ExpectedHead is exactly 0032_quant2_c09_cov"
  $head = Invoke-Native "candidate git HEAD" "git" @("-C", $ProjectDir, "rev-parse", "HEAD")
  $actualGitSha = $head.StdOut.Trim().ToLower()
  Log-Line ("candidate_git_sha=" + $actualGitSha)
  Assert-True ($actualGitSha -eq $ExpectedGitSha.ToLower()) "git HEAD equals ExpectedGitSha"
  $status = Invoke-Native "candidate tracked status" "git" @("-C", $ProjectDir, "status", "--porcelain", "--untracked-files=no")
  Assert-True ($status.StdOut.Trim() -eq "") "no tracked working-tree modifications"
  $actualScriptSha = Get-LfSha256 $PSCommandPath
  Log-Line ("candidate_script_lf_sha256=" + $actualScriptSha)
  Log-Line ("candidate_alembic_head_expected=" + $ExpectedHead)
  Assert-True ($actualScriptSha -eq $ExpectedScriptSha256.ToLower()) "script LF SHA256 equals ExpectedScriptSha256"
}

try {
  Log-Line ("run_id=" + $RunId + " control_dir=" + $ControlDir)
  Assert-True (-not $ControlDir.StartsWith($ProjectDir,
    [System.StringComparison]::OrdinalIgnoreCase)) `
    "controlled dir is outside the Git work tree"
  Assert-ScriptSyntax
  Assert-True (Test-Path $ProjectDir) "project dir exists"
  Assert-CandidateLock
  foreach ($rel in @("backend/Dockerfile", "backend/requirements.txt",
                     "backend/requirements-dev.txt",
                     "backend/alembic.ini", "backend/pyproject.toml",
                     "backend/tests/conftest.py",
                     "backend/tests/test_quant2_d02b01_index.py",
                     "backend/tests/test_quant2_d02b03_stock.py",
                     "backend/tests/test_quant2_d02b02_r1.py",
                     "backend/tests/test_quant2_d02b02_r11.py",
                      "backend/tests/test_quant2_d02b02_r11p1.py",
                     "backend/alembic/versions/0019_quant2_d02b01_index.py",
                     "backend/alembic/versions/0020_quant2_d02b02_etf.py",
                     "backend/alembic/versions/0021_quant2_d02b02_r1.py",
                     "backend/tests/test_quant2_d02b06_quality.py",
                     "backend/tests/test_quant2_d02b06_r1_quality.py",
                     "backend/tests/test_quant2_d02b06_r2_quality.py",
                     "backend/tests/test_quant2_d02b06_r3_quality.py",
                     "backend/alembic/versions/0024_quant2_d02b05_cross_source.py",
                     "backend/tests/test_quant2_d02b05_cross_source.py",
                     "backend/tests/test_quant2_d02b05_r1.py",
                      "backend/tests/test_quant2_d02b05_r2.py",
                      "backend/alembic/versions/0025_quant2_d02b06_quality.py",
                     "backend/alembic/versions/0026_quant2_c02_r5_fund_policy.py",
                     "backend/tests/test_quant2_d02bc02_r5_fund_policy.py",
                     "backend/alembic/versions/0028_quant2_s09_sim_ledger.py",
                      "backend/alembic/versions/0029_quant2_s09_sim_owner.py",
                      "backend/alembic/versions/0030_quant2_c07_c08_industry_commodity.py",
                      "backend/app/quant2/services/industry_commodity_service.py",
                      "backend/tests/test_quant2_c07_c08_industry_commodity.py",
                      "backend/alembic/versions/0031_quant2_c06_corp_evidence.py",
                      "backend/app/quant2/services/corp_action_evidence_service.py",
                      "backend/tests/test_quant2_c06_corp_action_evidence.py",
                      "backend/alembic/versions/0032_quant2_c09_coverage.py",
                      "backend/app/quant2/services/coverage_expansion_service.py",
                      "backend/app/quant2/api/coverage_routes.py",
                      "backend/tests/test_quant2_c09_coverage_expansion.py",
                     "backend/tests/test_quant2_c04_observation_log.py",
                     "backend/tests/test_quant2_c04_observation_wiring.py")) {
    Assert-True (Test-Path (Join-Path $ProjectDir $rel)) `
      ("project file exists " + $rel)
  }
  # Every required node must exist as a test function on the host,
  # and the D02-B06 test file must read the isolated-PG URL from
  # the environment (never silently fall back to embedded PG here).
  foreach ($node in $script:RequiredNodes) {
    $parts = $node -split "::", 2
    $testFile = Join-Path $ProjectDir ("backend/" + $parts[0])
    $hit = Select-String -LiteralPath $testFile -SimpleMatch `
      ("def " + $parts[1] + "(")
    Assert-True ($null -ne $hit) ("required node exists " + $node)
  }
  foreach ($rel in @("backend/tests/test_quant2_d02b06_quality.py",
                     "backend/tests/test_quant2_d02b06_r1_quality.py",
                     "backend/tests/test_quant2_d02b06_r2_quality.py",
                     "backend/tests/test_quant2_d02b06_r3_quality.py",
                     "backend/tests/test_quant2_d02b06_r3p1_quality.py",
                     "backend/tests/test_quant2_d02b06_r3p2_quality.py")) {
    $hit = Select-String -LiteralPath (Join-Path $ProjectDir $rel) `
      -SimpleMatch "D02B06_PG_TEST_URL"
    Assert-True ($null -ne $hit) `
      ("test file reads D02B06_PG_TEST_URL " + $rel)
  }
  $hitC01 = Select-String -LiteralPath (Join-Path $ProjectDir `
    "backend/tests/test_quant2_d02bc01_research_gate.py") `
    -SimpleMatch "D02BC01_PG_TEST_URL"
  Assert-True ($null -ne $hitC01) `
    "C01 test file reads D02BC01_PG_TEST_URL"
  Assert-True (@($script:RequiredNodes).Count -eq 491) "exactly 491 required D02-B-C02 nodes (473 prior + 18 product-nav real-NAV descriptive analytics + usability + on-demand single-fund + audit regressions)"
  $dockerVer = Invoke-Native "docker version" "docker" @(
    "version", "--format", "{{.Server.Version}}")
  $script:DockerOk = $true
  Log-Line ("docker_server_version=" + $dockerVer.StdOut.Trim())
  Build-Manifest
  New-FrozenContext
  New-EvidenceContext
  New-C02EvidenceContext

  if ($PreflightOnly) {
    Log-Line "PREFLIGHT ONLY: no container, network, image, or database created"
    $script:PreflightOk = $true
  }
  if (-not $PreflightOnly) {

  # ---- candidate image (whitelist context, never the project dir) ----
  # The context is built ONLY from manifest entries: Dockerfile,
  # requirements.txt, alembic.ini, backend/app/**/*.py,
  # backend/alembic/** (py + script.py.mako) and the whitelisted
  # backend/scripts/nav_batch_controlled.py (C25 runner tests). Unregistered files,
  # .bak/.dump/.env/database/evidence/credential files in the project
  # tree therefore cannot enter the image; owner backups are untouched.
  $ctx = Join-Path $ControlDir "buildctx"
  $script:BuildCtx = $ctx
  New-Item -ItemType Directory -Force -Path $ctx | Out-Null
  $expectedCtx = @()
  foreach ($line in Get-Content $script:ManifestFile) {
    $parts = @($line -split "  ", 2)
    $rel = $parts[1]
    $ctxRel = $null
    if ($rel -eq "backend/Dockerfile") { $ctxRel = "Dockerfile" }
    elseif ($rel -eq "backend/requirements.txt") { $ctxRel = "requirements.txt" }
    elseif ($rel -eq "backend/alembic.ini") { $ctxRel = "alembic.ini" }
    elseif ($rel.StartsWith("backend/app/") -or $rel.StartsWith("backend/alembic/") -or $rel.StartsWith("backend/scripts/")) {
      $ctxRel = $rel.Substring("backend/".Length)
    }
    if ($null -eq $ctxRel) { continue }
    $src = Join-Path $ProjectDir $rel
    $dst = Join-Path $ctx $ctxRel
    Copy-LfNormalized $src $dst
    $expectedCtx += $ctxRel
    $ch = (Get-FileHash $dst -Algorithm SHA256).Hash.ToLower()
    Assert-True ($ch -eq $parts[0]) ("build context hash matches manifest " + $rel)
  }
  $actualCtx = @(Get-ChildItem $ctx -Recurse -File | ForEach-Object {
    $_.FullName.Substring($ctx.Length + 1).Replace([string][char]92, "/") })
  $expectedCtxSorted = @($expectedCtx | Sort-Object)
  $actualCtxSorted = @($actualCtx | Sort-Object)
  Assert-True (($actualCtxSorted -join "`n") -eq ($expectedCtxSorted -join "`n")) "build context file set exactly equals manifest whitelist"
  $leaks = @(Get-ChildItem $ctx -Recurse -File | Where-Object {
    $_.Name -eq ".env" -or $_.Name -like "*.env*" -or
    $_.Extension -in @(".bak", ".dump", ".db", ".sqlite", ".sqlite3", ".zip", ".pem", ".key") })
  Assert-True (@($leaks).Count -eq 0) "build context contains no env, backup, dump, database, evidence, or credential file"
  Log-Line ("build_context_files=" + @($actualCtxSorted).Count)
  [void](Invoke-Native "build candidate image (minimal context)" `
    "docker" @("build", "--label",
      ("d02bc01.manifest.sha256=" + $script:ManifestHash),
      "--label", ("d02bc01.run=" + $RunId),
      "-t", $CandidateImage, $ctx))
  $script:CandidateBuilt = $true
  $imgJson = (Invoke-Native "inspect candidate image" "docker" @(
    "image", "inspect", $CandidateImage)).StdOut
  $img = @(($imgJson | ConvertFrom-Json))[0]
  Log-Line ("image_entrypoint=" + ($img.Config.Entrypoint -join " "))
  Log-Line ("image_cmd=" + ($img.Config.Cmd -join " "))
  Log-Line ("image_workdir=" + $img.Config.WorkingDir)
  Assert-True ($img.Config.Labels.'d02bc01.manifest.sha256' -eq `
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
  $testCtxFiles = @(Get-ChildItem $testCtx -Recurse -File | ForEach-Object { $_.Name })
  Assert-True ((@($testCtxFiles | Sort-Object) -join ",") -eq "Dockerfile") "test build context contains exactly the generated Dockerfile"
  [void](Invoke-Native "build test image (minimal context)" "docker" @(
    "build", "--label", ("d02bc01.run=" + $RunId),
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
    "network", "create", "--label", ("d02bc01.run=" + $RunId), $Network))
  $script:NetworkCreated = $true
  [void](Invoke-Native "start isolated postgres" "docker" @(
    "run", "-d", "--name", $PgContainer, "--network", $Network,
    "--label", ("d02bc01.run=" + $RunId),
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
  $pgVersion = Iso-Sql "postgres" (Get-Sql "server_version" $null)
  Log-Line ("isolated_postgres_version=" + $pgVersion)
  Assert-True ($pgVersion -match '^1[5-9]\.') `
    "isolated postgres major version >= 15"
  $script:PgSystemId = Iso-Sql "postgres" `
    (Get-Sql "instance_identity" $null)
  Assert-True ($script:PgSystemId -match '^\d+$') `
    "isolated postgres system_identifier read from its own container"
  Log-Line ("isolated_postgres_system_identifier=" + $script:PgSystemId)
  [void](Iso-Sql "postgres" (Get-Sql "create_database" @{ DB = $TestDb }))
  [void](Iso-Sql "postgres" (Get-Sql "create_database" @{ DB = $PgTestDb }))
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
    ("D02B06_PG_TEST_URL=" + $pgTestUrl),
    ("D02B01_PG_TEST_URL=" + $pgTestUrl),
    "D02B06_DOCKER_ACCEPTANCE=1",
    "D02B01_DOCKER_ACCEPTANCE=1")
  $testCred = New-CredentialFile "test-cred.env" @(
    ("DATABASE_URL=" + $pgTestUrl),
    ("TEST_DATABASE_URL=" + $pgTestUrl),
    ("D02B06_PG_TEST_URL=" + $pgTestUrl),
    ("D02B01_PG_TEST_URL=" + $pgTestUrl),
    "D02B06_DOCKER_ACCEPTANCE=1",
    "D02B01_DOCKER_ACCEPTANCE=1",
    "D02B06_ACCEPTANCE_SCRIPT=/accept-script/D02-B-C01-Docker-PG-Acceptance.ps1",
    "D02B06_FROZEN_DIR=/accept-frozen",
    "D02B06_MANIFEST=/accept-manifest.txt",
    ("D02BC01_PG_TEST_URL=" + $pgTestUrl),
    "D02BC01_DOCKER_ACCEPTANCE=1",
    "D02BC01_ACCEPTANCE_SCRIPT=/accept-script/D02-B-C01-Docker-PG-Acceptance.ps1",
    "D02BC01_FROZEN_DIR=/accept-frozen",
    "D02BC01_MANIFEST=/accept-manifest.txt",
    "D02BC01_FRONTEND_QUANT_DIR=/accept-frontend-quant",
    "D02BC01_FRONTEND_TESTS_DIR=/accept-frontend-tests",
    "D02BC01_WORKER_SERVER=/accept-worker/server.py",
    "D02BC01_COMPOSE_QUANT=/accept-compose.yml",
    "D02BC02_DOCKER_ACCEPTANCE=1",
    "D02BC02_ACCEPTANCE_SCRIPT=/accept-script/D02-B-C02-Docker-PG-Acceptance.ps1",
    "D02BC02_FROZEN_DIR=/accept-frozen",
    "D02BC02_EVIDENCE_DIR=/accept-c02-evidence",
    ("D02BC01_PG_EXPECTED_HOST=" + $PgContainer),
    ("D02BC01_PG_EXPECTED_DB=" + $PgTestDb),
    "D02BC01_PG_EXPECTED_USER=accept_admin",
    ("D02BC01_PG_EXPECTED_SYSTEM_ID=" + $script:PgSystemId))
  $helperMount = $script:HelperDir + ":/accept:ro"
  $manifestMount = $script:ManifestFile + ":/accept-manifest.txt:ro"
  # P0-02: never mount the project tests directory. Copy ONLY the
  # manifest's tracked test files (LF-normalized) into this run's
  # controlled directory, verify exact set + hashes, mount read-only.
  # Local .bak/.dump/compose.s023.local.yml are untouched.
  $testsCtx = Join-Path $ControlDir "tests-ctx"
  $script:TestsCtx = $testsCtx
  New-Item -ItemType Directory -Force -Path $testsCtx | Out-Null
  $expectedTests = @()
  foreach ($line in Get-Content $script:ManifestFile) {
    $parts = @($line -split "  ", 2)
    $rel = $parts[1]
    if (-not $rel.StartsWith("backend/tests/")) { continue }
    $dst = Join-Path $testsCtx $rel.Substring("backend/tests/".Length)
    Copy-LfNormalized (Join-Path $ProjectDir $rel) $dst
    $expectedTests += $rel.Substring("backend/tests/".Length)
    $ch = (Get-FileHash $dst -Algorithm SHA256).Hash.ToLower()
    Assert-True ($ch -eq $parts[0]) ("tests context hash matches manifest " + $rel)
  }
  $actualTests = @(Get-ChildItem $testsCtx -Recurse -File | ForEach-Object {
    $_.FullName.Substring($testsCtx.Length + 1).Replace([string][char]92, "/") })
  Assert-True ((@($actualTests | Sort-Object) -join "`n") -eq (@($expectedTests | Sort-Object) -join "`n")) "tests context file set exactly equals tracked manifest tests"
  Log-Line ("tests_context_files=" + @($actualTests).Count)
  $testsMount = $testsCtx + ":/app/tests:ro"
  # R1-P1 P0-02: hash-verified controlled evidence context only,
  # read-only; never the project working tree.
  $scriptMount = $script:ScriptMount
  $b06ScriptMount = $script:B06ScriptMount
  $c02ScriptMount = $script:C02ScriptMount
  # R3: mount ONLY the hash-verified controlled frozen context
  # (verbatim locked-commit blob bytes), never the working tree.
  $frozenMount = $script:FrozenCtx + ":/accept-frozen:ro"
  $frontendMount = $script:FrontendMount
  $frontendTestsMount = $script:FrontendTestsMount
  $workerMount = $script:WorkerMount
  $composeMount = $script:ComposeMount
  $c02EvidenceMount = $script:C02EvidenceMount
  $outDir = Join-Path $ControlDir "out"
  New-Item -ItemType Directory -Force -Path $outDir | Out-Null
  $outMount = $outDir + ":/accept-out"
  $script:JunitFile = Join-Path $outDir "junit.xml"

  function Invoke-Candidate {
    param([string]$Name, [string[]]$PyArgs, [string[]]$Mounts,
          [string]$Image = $CandidateImage,
          [string]$CredFile = $migCred)
    $runArgs = @("run", "--rm", "--network", $Network,
                 "--label", ("d02bc01.run=" + $RunId),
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
    "/accept/identity.py", "DATABASE_URL", $TestDb,
    "accept_admin", $script:PgSystemId) @($helperMount)
  Assert-True ($r.StdOut.Trim() -eq $TestDb) `
    "migration DATABASE_URL is exactly the isolated migration db"
  $r = Invoke-Candidate "identity D02B06_PG_TEST_URL" @(
    "/accept/identity.py", "D02B06_PG_TEST_URL", $PgTestDb,
    "accept_admin", $script:PgSystemId) `
    @($helperMount) $TestImage $testCred
  Assert-True ($r.StdOut.Trim() -eq $PgTestDb) `
    "D02B06_PG_TEST_URL is exactly the isolated PG test db"
  $r = Invoke-Candidate "identity D02BC01_PG_TEST_URL" @(
    "/accept/identity.py", "D02BC01_PG_TEST_URL", $PgTestDb,
    "accept_admin", $script:PgSystemId) `
    @($helperMount) $TestImage $testCred
  Assert-True ($r.StdOut.Trim() -eq $PgTestDb) `
    "D02BC01_PG_TEST_URL db/user/server instance is this run's isolated instance"
  [void](Invoke-Candidate "image source matches manifest" @(
    "/accept/verify_manifest.py", "/accept-manifest.txt", "image") `
    @($helperMount, $manifestMount))
  [void](Invoke-Candidate "pytest present in test image" @(
    "-m", "pytest", "--version") $null $TestImage $testCred)
  [void](Invoke-Candidate "mounted tests match manifest" @(
    "/accept/verify_manifest.py", "/accept-manifest.txt", "tests") `
    @($helperMount, $manifestMount, $testsMount, $scriptMount) $TestImage $testCred)

  # ---- migration roundtrip on the isolated migration DB only ----
  # 0024 -> head -> 0024 -> head. Head must be 0026 (R5).
  $heads = Invoke-Candidate "alembic heads" @(
    "-m", "alembic", "heads") $null
  $headLines = @($heads.StdOut -split "`r?`n" |
    Where-Object { $_ -match '^\d{4}_' })
  Assert-True (@($headLines).Count -eq 1) "alembic exactly one head"
  $Head = @($headLines[0] -split "\s+")[0]
  Log-Line ("alembic_head=" + $Head)
  Assert-True ($Head -match '^\d{4}_') "alembic head revision parsed"
  Assert-True ($Head -eq $ExpectedHead) "alembic head equals locked ExpectedHead"
  [void](Invoke-Candidate "alembic upgrade 0023" @(
    "-m", "alembic", "upgrade", $DowngradeTarget) $null)
  $current = Invoke-Candidate "alembic current at 0023" @(
    "-m", "alembic", "current") $null
  Assert-True ($current.StdOut -match [regex]::Escape($DowngradeTarget)) `
    "alembic current is 0023 in isolated db"
  $d02Tables = "('quant2_quality_rule_versions','quant2_quality_runs'," +
    "'quant2_quality_adjudications')"
  $n = Iso-Sql $TestDb (Get-Sql "table_count_in" @{ TABLES = $d02Tables })
  Assert-True ($n -eq "0") "no D02-B06 tables at 0023"
  [void](Invoke-Candidate "alembic upgrade head" @(
    "-m", "alembic", "upgrade", "head") $null)
  $current = Invoke-Candidate "alembic current at head" @(
    "-m", "alembic", "current") $null
  Assert-True ($current.StdOut -match [regex]::Escape($Head)) `
    "alembic current is head in isolated db"
  [void](Invoke-Candidate "alembic check at head" @(
    "-m", "alembic", "check") $null)
  [void](Invoke-Candidate "alembic downgrade 0023" @(
    "-m", "alembic", "downgrade", $DowngradeTarget) $null)
  $current = Invoke-Candidate "alembic current after downgrade" @(
    "-m", "alembic", "current") $null
  Assert-True ($current.StdOut -match [regex]::Escape($DowngradeTarget)) `
    "alembic current is 0023 after downgrade"
  $n = Iso-Sql $TestDb (Get-Sql "table_count_in" @{ TABLES = $d02Tables })
  Assert-True ($n -eq "0") "D02-B06 tables removed by downgrade to 0023"
  [void](Invoke-Candidate "alembic re-upgrade head" @(
    "-m", "alembic", "upgrade", "head") $null)
  $current = Invoke-Candidate "alembic current after roundtrip" @(
    "-m", "alembic", "current") $null
  Assert-True ($current.StdOut -match [regex]::Escape($Head)) `
    "alembic current is head after roundtrip"
  [void](Invoke-Candidate "alembic check after roundtrip" @(
    "-m", "alembic", "check") $null)

  # ---- D02-B06 schema contract vs real PG system catalog ----
  # Every entry is verified with its exact object TYPE, schema,
  # table and (for indexes/PK) ordered columns. A CHECK constraint
  # can never satisfy an INDEX entry and vice versa.
  foreach ($entry in $script:SchemaContract) {
    $f = @($entry -split "\|")
    $kind = $f[0]
    if ($kind -eq "TABLE") {
      $n = Iso-Sql $TestDb (Get-Sql "table_exists" @{
        SCHEMA = $f[1]; TABLE = $f[2] })
      Assert-True ($n -eq "1") ("contract table exists " + $entry)
    } elseif ($kind -eq "INDEX") {
      $sql = Get-Sql "index_exact" @{ OBJECT = $f[3] }
      $got = Iso-Sql $TestDb $sql
      $want = $f[1] + "|" + $f[2] + "|" + $f[3] + "|" + $f[4] +
        "|" + $f[5] + "|" + $f[6]
      Log-Line ("contract_index " + $entry + " catalog=" + $got)
      Assert-True ($got -eq $want) ("contract index exact " + $entry)
    } elseif ($kind -eq "CHECK" -or $kind -eq "PK") {
      $ctype = "c"
      if ($kind -eq "PK") { $ctype = "p" }
      $sql = Get-Sql "constraint_exact" @{
        OBJECT = $f[3]; CTYPE = $ctype }
      $got = Iso-Sql $TestDb $sql
      $want = $f[1] + "|" + $f[2] + "|" + $f[3]
      Assert-True ($got -eq $want) ("contract constraint exact " + $entry)
      if ($kind -eq "PK") {
        $cols = Iso-Sql $TestDb (Get-Sql "pk_columns" @{
          OBJECT = $f[3] })
        Assert-True ($cols -eq $f[4]) ("contract pk columns " + $entry)
      }
    } elseif ($kind -eq "FKCOUNT" -or $kind -eq "UNIQUECOUNT") {
      $ctype = "f"
      if ($kind -eq "UNIQUECOUNT") { $ctype = "u" }
      $n = Iso-Sql $TestDb (Get-Sql "constraint_count" @{
        SCHEMA = $f[1]; TABLE = $f[2]; CTYPE = $ctype })
      Assert-True ($n -eq $f[3]) ("contract count exact " + $entry)
    } else {
      throw ("ASSERT FAILED: unknown schema contract kind " + $entry)
    }
  }
  Log-Line ("ASSERT PASS: schema contract entries verified " +
    @($script:SchemaContract).Count)

  # ---- required tests, JUnit exported to controlled host dir ----
  [void](Invoke-Candidate "required D02-B-C01 tests" @(
    "/accept/run_required_pytest.py",
    "/accept/required_nodes.txt") @($helperMount, $testsMount, $outMount, $scriptMount, $b06ScriptMount, $c02ScriptMount, $frozenMount, $manifestMount, $frontendMount, $frontendTestsMount, $workerMount, $composeMount, $c02EvidenceMount) $TestImage $testCred)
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
  Assert-True (@($suites).Count -ge 1) "JUnit XML has a testsuite"
  $totTests = 0; $totFail = 0; $totErr = 0; $totSkip = 0
  foreach ($s in $suites) {
    $totTests += [int]$s.tests
    $totFail += [int]$s.failures
    $totErr += [int]$s.errors
    $totSkip += [int]$s.skipped
  }
  Log-Line ("junit_totals tests=" + $totTests + " failures=" +
    $totFail + " errors=" + $totErr + " skipped=" + $totSkip)
  Assert-True ($totTests -eq @($script:RequiredNodes).Count) `
    "JUnit test count equals required node count"
  Assert-True (($totFail + $totErr + $totSkip) -eq 0) `
    "JUnit has zero failures, errors, and skips"
  Log-Line "ASSERT PASS: all required nodes executed and passed (JUnit)"

  $idle = Iso-Sql "postgres" (Get-Sql "idle_in_transaction" $null)
  Assert-True ($idle -eq "0") `
    "no idle in transaction on isolated instance"
  $script:MainOk = $true
  }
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
        "ps", "-a", "--filter", ("label=d02bc01.run=" + $RunId),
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
  foreach ($d in @($script:BuildCtx, $script:TestCtx, $script:TestsCtx, $script:FrozenCtx, $script:EvidenceCtx, $script:C02EvidenceCtx)) {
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
  if (@($cleanupErrors).Count -eq 0) {
    $script:CleanupOk = $true
    Log-Line ("ASSERT PASS: isolated container and volumes, " +
      "network, images, credential files, build, tests, frozen and evidence contexts " +
      "cleaned and verified absent")
  } else {
    foreach ($e in $cleanupErrors) {
      Log-Line ("CLEANUP FAILED: " + $e)
    }
  }
}
if ($PreflightOnly) {
  if ($script:PreflightOk -and $script:CleanupOk) {
    Log-Line "D02BC02_DOCKER_POSTGRESQL_PREFLIGHT_PASS"
    Log-Line ("log=" + $Log)
    Log-Line ("manifest=" + $script:ManifestFile + " manifest_sha256=" + $script:ManifestHash)
    exit 0
  }
  Log-Line "D02BC02_DOCKER_POSTGRESQL_PREFLIGHT_FAIL"
  if ($script:Failure) { Log-Line ("failure=" + $script:Failure) }
  Log-Line ("log=" + $Log)
  exit 1
}
if ($script:MainOk -and $script:CleanupOk) {
  Log-Line "D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS"
  Log-Line ("log=" + $Log)
  Log-Line ("manifest=" + $script:ManifestFile +
    " manifest_sha256=" + $script:ManifestHash)
  Log-Line ("junit=" + $script:JunitFile)
  exit 0
}
Log-Line "D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_FAIL"
if ($script:Failure) { Log-Line ("failure=" + $script:Failure) }
Log-Line ("log=" + $Log)
exit 1
