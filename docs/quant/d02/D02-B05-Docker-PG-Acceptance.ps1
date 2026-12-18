# D02-B05 / D02-B05-R1 / D02-B05-R2 Docker PostgreSQL acceptance (owner PC, PS 5.1)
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
# Test interface contract (backend/tests/test_quant2_d02b05_cross_source.py):
# - D02B05_PG_TEST_URL: SQLAlchemy URL of an EMPTY database on this
#   run's isolated Docker PostgreSQL (separate from the migration
#   database). PG tests must use it when set and must FAIL, never
#   skip, when D02B05_DOCKER_ACCEPTANCE=1 but the URL is missing or
#   unreachable. Tests migrate that database themselves (alembic
#   upgrade head) or create schema, use unique fund codes or clean
#   their own rows, and must not import pgserver at module level.
# - Required nodes are the fixed list below; no parametrization on
#   required nodes (JUnit name must equal the function name).
param(
  [string]$ProjectDir = (Join-Path $env:USERPROFILE "lianghua-s023-review"),
  [string]$PgImage = "postgres:16",
  [string]$ExpectedGitSha = "",
  [string]$ExpectedHead = "0024_quant2_d02b05_xsrc",
  [string]$ExpectedScriptSha256 = "",
  [switch]$PreflightOnly
)
$ErrorActionPreference = "Stop"
$ProjectDir = $ProjectDir.TrimEnd('\')

$Stamp = Get-Date -Format "yyyyMMddHHmmss"
$Rand = Get-Random -Minimum 100000 -Maximum 999999
$RunId = $Stamp + "-" + $Rand
$ControlRoot = Join-Path $env:LOCALAPPDATA "lianghua-d02b05"
$ControlDir = Join-Path $ControlRoot $RunId
$Log = Join-Path $ControlDir "acceptance.log"
$TestDb = "d02b05_accept_" + $Rand
$PgTestDb = $TestDb + "_tests"
$PgContainer = "d02b05-pg-" + $RunId
$Network = "d02b05-net-" + $RunId
$CandidateImage = "lianghua-d02b05-candidate:" + $RunId
$TestImage = "lianghua-d02b05-candidate-test:" + $RunId
$DowngradeTarget = "0023_quant2_d02b04_corp_action"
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
# D02-B05: EVERY SQL statement this script sends to PostgreSQL
# lives verbatim in this one template table (tokens __NAME__ are
# substituted by Get-Sql). backend/tests/
# test_quant2_d02b05_contracts.py extracts these exact strings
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

# D02-B05 unified schema acceptance contract (60 entries: 3 TABLE,
# 3 PK, 26 INDEX, 22 CHECK, 3 FKCOUNT, 3 UNIQUECOUNT). This is the
# single object list the Docker script verifies against the real
# PostgreSQL system catalog; backend/tests/
# test_quant2_d02b05_contracts.py parses these exact entries and
# reconciles them with the ORM models and migration 0024, so the
# three cannot drift silently (B04 R1 lesson: a CHECK constraint
# must never be asserted as an INDEX).
$script:SchemaContract = @(
  "TABLE|public|quant2_source_lineage_versions",
  "TABLE|public|quant2_cross_source_evidence",
  "TABLE|public|quant2_conflict_governance_versions",
  "PK|public|quant2_source_lineage_versions|quant2_source_lineage_versions_pkey|id",
  "PK|public|quant2_cross_source_evidence|quant2_cross_source_evidence_pkey|id",
  "PK|public|quant2_conflict_governance_versions|quant2_conflict_governance_versions_pkey|id",
  "INDEX|public|quant2_source_lineage_versions|ix_q2_lineage_identity|provider_id,data_domain,version|nonunique|btree",
  "INDEX|public|quant2_source_lineage_versions|ix_q2_lineage_pit|provider_id,data_domain,available_at|nonunique|btree",
  "INDEX|public|quant2_source_lineage_versions|ix_quant2_source_lineage_versions_data_domain|data_domain|nonunique|btree",
  "INDEX|public|quant2_source_lineage_versions|ix_quant2_source_lineage_versions_provider_id|provider_id|nonunique|btree",
  "INDEX|public|quant2_source_lineage_versions|ix_quant2_source_lineage_versions_raw_payload_hash|raw_payload_hash|nonunique|btree",
  "INDEX|public|quant2_source_lineage_versions|ix_quant2_source_lineage_versions_upstream_source_id|upstream_source_id|nonunique|btree",
  "INDEX|public|quant2_cross_source_evidence|ix_q2_xsrc_avail|security_id,available_at|nonunique|btree",
  "INDEX|public|quant2_cross_source_evidence|ix_q2_xsrc_logical|logical_key,result_status|nonunique|btree",
  "INDEX|public|quant2_cross_source_evidence|ix_q2_xsrc_pit|security_id,data_domain,verification_cutoff|nonunique|btree",
  "INDEX|public|quant2_cross_source_evidence|ix_quant2_cross_source_evidence_code|code|nonunique|btree",
  "INDEX|public|quant2_cross_source_evidence|ix_quant2_cross_source_evidence_data_domain|data_domain|nonunique|btree",
  "INDEX|public|quant2_cross_source_evidence|ix_quant2_cross_source_evidence_evidence_hash|evidence_hash|nonunique|btree",
  "INDEX|public|quant2_cross_source_evidence|ix_quant2_cross_source_evidence_left_source|left_source|nonunique|btree",
  "INDEX|public|quant2_cross_source_evidence|ix_quant2_cross_source_evidence_logical_key|logical_key|nonunique|btree",
  "INDEX|public|quant2_cross_source_evidence|ix_quant2_cross_source_evidence_market|market|nonunique|btree",
  "INDEX|public|quant2_cross_source_evidence|ix_quant2_cross_source_evidence_result_status|result_status|nonunique|btree",
  "INDEX|public|quant2_cross_source_evidence|ix_quant2_cross_source_evidence_right_source|right_source|nonunique|btree",
  "INDEX|public|quant2_cross_source_evidence|ix_quant2_cross_source_evidence_security_id|security_id|nonunique|btree",
  "INDEX|public|quant2_cross_source_evidence|ix_quant2_cross_source_evidence_supersedes_evidence_id|supersedes_evidence_id|nonunique|btree",
  "INDEX|public|quant2_conflict_governance_versions|ix_q2_conflict_gov_pit|evidence_id,available_at|nonunique|btree",
  "INDEX|public|quant2_conflict_governance_versions|ix_q2_conflict_gov_security|security_id,available_at|nonunique|btree",
  "INDEX|public|quant2_conflict_governance_versions|ix_quant2_conflict_governance_versions_action_hash|action_hash|nonunique|btree",
  "INDEX|public|quant2_conflict_governance_versions|ix_quant2_conflict_governance_versions_code|code|nonunique|btree",
  "INDEX|public|quant2_conflict_governance_versions|ix_quant2_conflict_governance_versions_evidence_id|evidence_id|nonunique|btree",
  "INDEX|public|quant2_conflict_governance_versions|ix_quant2_conflict_governance_versions_market|market|nonunique|btree",
  "INDEX|public|quant2_conflict_governance_versions|ix_quant2_conflict_governance_versions_security_id|security_id|nonunique|btree",
  "CHECK|public|quant2_source_lineage_versions|ck_q2_lineage_auth",
  "CHECK|public|quant2_source_lineage_versions|ck_q2_lineage_avail_d",
  "CHECK|public|quant2_source_lineage_versions|ck_q2_lineage_domain",
  "CHECK|public|quant2_source_lineage_versions|ck_q2_lineage_indep_evidence",
  "CHECK|public|quant2_source_lineage_versions|ck_q2_lineage_independence",
  "CHECK|public|quant2_source_lineage_versions|ck_q2_lineage_role",
  "CHECK|public|quant2_cross_source_evidence|ck_q2_xsrc_comparability",
  "CHECK|public|quant2_cross_source_evidence|ck_q2_xsrc_domain",
  "CHECK|public|quant2_cross_source_evidence|ck_q2_xsrc_identity",
  "CHECK|public|quant2_cross_source_evidence|ck_q2_xsrc_indep_count",
  "CHECK|public|quant2_cross_source_evidence|ck_q2_xsrc_independence",
  "CHECK|public|quant2_cross_source_evidence|ck_q2_xsrc_market",
  "CHECK|public|quant2_cross_source_evidence|ck_q2_xsrc_never_formal",
  "CHECK|public|quant2_cross_source_evidence|ck_q2_xsrc_result",
  "CHECK|public|quant2_cross_source_evidence|ck_q2_xsrc_scope",
  "CHECK|public|quant2_cross_source_evidence|ck_q2_xsrc_selection_basis",
  "CHECK|public|quant2_cross_source_evidence|ck_q2_xsrc_source_count",
  "CHECK|public|quant2_cross_source_evidence|ck_q2_xsrc_verified_gate",
  "CHECK|public|quant2_conflict_governance_versions|ck_q2_conflict_gov_action",
  "CHECK|public|quant2_conflict_governance_versions|ck_q2_conflict_gov_identity",
  "CHECK|public|quant2_conflict_governance_versions|ck_q2_conflict_gov_market",
  "CHECK|public|quant2_conflict_governance_versions|ck_q2_conflict_gov_selection",
  "FKCOUNT|public|quant2_source_lineage_versions|0",
  "UNIQUECOUNT|public|quant2_source_lineage_versions|0",
  "FKCOUNT|public|quant2_cross_source_evidence|0",
  "UNIQUECOUNT|public|quant2_cross_source_evidence|0",
  "FKCOUNT|public|quant2_conflict_governance_versions|0",
  "UNIQUECOUNT|public|quant2_conflict_governance_versions|0"
)

# D02-B05 frozen-spec contract: name|repo-relative path|expected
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

# Fixed required test nodes: 34 D02-B05 cross-source tests + 11
# D02-B05 contract tests (schema/SQL/frozen/preflight gates) +
# 24 D02-B05-R1 regression tests + 17 D02-B05-R2 regression tests
# + 6 D02-B05-R3 regression tests
# (all 86 R2 nodes retained, 92 total)
# (JUnit expected must equal seen). Script-static test reads this
# script via the hash-verified read-only mount at
# $env:D02B05_ACCEPTANCE_SCRIPT inside the test container.
$script:RequiredNodes = @(
  "tests/test_quant2_d02b05_cross_source.py::test_b05_pseudo_independence_same_upstream",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_independence_unknown_default",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_independence_evidenced_distinct_upstreams",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_lineage_future_not_visible_at_cutoff",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_lineage_aba_versions_retained",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_cross_market_same_code_distinct",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_adjustment_basis_isolation",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_unit_conversion_lots_and_ten_thousand",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_unit_unknown_blocks_numeric",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_rounding_dividend_600519",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_numeric_conflict_over_tolerance",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_source_lag_corporate_action",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_missing_data_not_zero_filled",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_granularity_300750_annual_special",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_temporal_mismatch_record_date",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_factor_different_base_ratio_only",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_factor_unknown_base_no_prev_unresolved",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_factor_300750_b04_fail_retained",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_future_source_record_blocked",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_future_evidence_and_governance_blocked",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_aba_revision_reproduced",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_conflict_selection_does_not_release",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_historical_cutoff_strict_boundary",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_current_agreement_not_historical_upgrade",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_verified_historical_pit_still_not_formal",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_superseded_derivation_append_only",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_version_conflict_same_instant",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_api_default_off_login_csrf_operator",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_switches_default_off",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_sample_validation_allowlist_failure_recorded",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_migration_head_roundtrip_nonempty_blocked",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_pg_constraints_real",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_frozen_spec_unchanged",
  "tests/test_quant2_d02b05_cross_source.py::test_b05_script_nodes_and_head",
  "tests/test_quant2_d02b05_contracts.py::test_b05c_contract_objects_exist_in_orm",
  "tests/test_quant2_d02b05_contracts.py::test_b05c_contract_object_types_distinct",
  "tests/test_quant2_d02b05_contracts.py::test_b05c_contract_schema_table_index_columns",
  "tests/test_quant2_d02b05_contracts.py::test_b05c_orm_migration_consistent",
  "tests/test_quant2_d02b05_contracts.py::test_b05c_pg_catalog_matches_contract",
  "tests/test_quant2_d02b05_contracts.py::test_b05c_wrong_object_name_detected",
  "tests/test_quant2_d02b05_contracts.py::test_b05c_sql_templates_single_source",
  "tests/test_quant2_d02b05_contracts.py::test_b05c_all_ps_sql_executed_verbatim",
  "tests/test_quant2_d02b05_contracts.py::test_b05c_frozen_binary_integrity_mechanism",
  "tests/test_quant2_d02b05_contracts.py::test_b05c_preflight_and_cleanup_gates",
  "tests/test_quant2_d02b05_contracts.py::test_b05c_script_nodes_match_actual",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_business_date_shanghai_utc_boundaries",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_price_1000_vs_1040_never_rounding",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_rounding_requires_precision_evidence",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_precision_evidence_unit_and_representability",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_rounding_converts_each_original_unit",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_nonzero_within_tolerance_not_exact",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_amount_relative_tolerance_profile",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_factor_prev_date_must_precede",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_factor_prev_version_conflict_blocks",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_factor_step_caliber_binding_and_intermediate",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_factor_historical_requires_all_a",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_factor_b04_fail_blocks_verified",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_supersedes_relation_validation",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_forged_future_supersedes_never_rewrites",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_governance_bound_candidate_and_strict_time",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_governance_forged_chain_hidden_at_cutoff",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_conflicts_coverage_audit_vs_current",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_cross_domain_lineage_never_grants_independence",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_lineage_conflict_and_backdating_fail_closed",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_forward_adjusted_pair_not_comparable",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_corp_currency_status_composition_rights",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_corp_version_conflict_same_instant",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_evidence_binds_lineage_versions",
  "tests/test_quant2_d02b05_r1.py::test_b05r1_script_nodes_contract_and_manifest_refs",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_factor_secondary_record_binding_fail_closed",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_corp_aggregate_every_event_bound",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_missing_manifest_version_hash_fail_closed",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_forged_supersedes_incomplete_binding_no_effect",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_lineage_proof_bound_and_conflict_records",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_governance_coverage_exclude_invalid",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_legacy_v2_reconstruction_and_mixed_b04",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_corp_ex_date_revision_a_to_b",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_corp_ex_date_revision_b_to_a",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_corp_cancellation_revision",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_corp_same_instant_conflict_bound",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_corp_subtype_currency_announcement_caliber",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_b04_current_fail_never_rewrites_historical",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_b04_historical_and_current_fail_block",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_b04_300750_fail_and_tolerance_retained",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_b04_same_instant_conflict_fail_closed",
  "tests/test_quant2_d02b05_r2.py::test_b05r2_script_nodes_contract_and_manifest_refs",
  "tests/test_quant2_d02b05_r3.py::test_b05r3_distinct_explicit_ids_same_ann_subtype_diff_ex",
  "tests/test_quant2_d02b05_r3.py::test_b05r3_distinct_explicit_ids_same_ann_subtype_same_ex",
  "tests/test_quant2_d02b05_r3.py::test_b05r3_unidentified_row_never_bridges_explicit_ids",
  "tests/test_quant2_d02b05_r3.py::test_b05r3_same_explicit_id_revision_a_b_a",
  "tests/test_quant2_d02b05_r3.py::test_b05r3_ambiguous_identity_without_explicit_id_no_verify",
  "tests/test_quant2_d02b05_r3.py::test_b05r3_invalid_logical_event_id_rejected"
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
  foreach ($entry in $script:FrozenSpec) {
    if ($Rel -eq @($entry -split "\|")[1]) { return $true }
  }
  if ($Rel -in @("backend/Dockerfile", "backend/requirements.txt",
                 "backend/requirements-dev.txt", "backend/alembic.ini",
                 "backend/pyproject.toml",
                 "docs/quant/d02/D02-B05-Docker-PG-Acceptance.ps1")) {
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
                        "check_junit.py", "required_nodes.txt")) {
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
                      "backend/tests/test_quant2_d02b03_stock.py",
                      "backend/alembic/versions/0019_quant2_d02b01_index.py",
                      "backend/alembic/versions/0020_quant2_d02b02_etf.py",
                      "backend/alembic/versions/0021_quant2_d02b02_r1.py",
                      "backend/tests/test_quant2_d02b05_contracts.py",
                      "backend/alembic/versions/0023_quant2_d02b04_corp_action.py",
                      "backend/tests/test_quant2_d02b05_cross_source.py",
                      "backend/alembic/versions/0024_quant2_d02b05_cross_source.py",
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
                      "docs/quant/d02/D02-B05-Docker-PG-Acceptance.ps1")) {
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

function Assert-CandidateLock {
  # Exact candidate lock: Git SHA + Alembic head + LF script SHA256.
  # Missing or malformed expectations fail closed in both modes.
  Assert-True ($ExpectedGitSha -match '^[0-9a-fA-F]{40}$') "ExpectedGitSha is a full 40-hex commit SHA"
  Assert-True ($ExpectedScriptSha256 -match '^[0-9a-fA-F]{64}$') "ExpectedScriptSha256 is a full 64-hex SHA256"
  Assert-True ($ExpectedHead -eq "0024_quant2_d02b05_xsrc") "ExpectedHead is exactly 0024_quant2_d02b05_xsrc"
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
                      "backend/tests/test_quant2_d02b03_stock.py",
                     "backend/alembic/versions/0019_quant2_d02b01_index.py",
                     "backend/alembic/versions/0020_quant2_d02b02_etf.py",
                     "backend/alembic/versions/0021_quant2_d02b02_r1.py",
                     "backend/tests/test_quant2_d02b05_contracts.py",
                     "backend/alembic/versions/0023_quant2_d02b04_corp_action.py",
                     "backend/tests/test_quant2_d02b05_cross_source.py",
                     "backend/tests/test_quant2_d02b05_r1.py",
                      "backend/tests/test_quant2_d02b05_r2.py",
                     "backend/alembic/versions/0024_quant2_d02b05_cross_source.py")) {
    Assert-True (Test-Path (Join-Path $ProjectDir $rel)) `
      ("project file exists " + $rel)
  }
  # Every required node must exist as a test function on the host,
  # and the D02-B05 test file must read the isolated-PG URL from
  # the environment (never silently fall back to embedded PG here).
  foreach ($node in $script:RequiredNodes) {
    $parts = $node -split "::", 2
    $testFile = Join-Path $ProjectDir ("backend/" + $parts[0])
    $hit = Select-String -LiteralPath $testFile -SimpleMatch `
      ("def " + $parts[1] + "(")
    Assert-True ($null -ne $hit) ("required node exists " + $node)
  }
  foreach ($rel in @("backend/tests/test_quant2_d02b05_cross_source.py")) {
    $hit = Select-String -LiteralPath (Join-Path $ProjectDir $rel) `
      -SimpleMatch "D02B05_PG_TEST_URL"
    Assert-True ($null -ne $hit) `
      ("test file reads D02B05_PG_TEST_URL " + $rel)
  }
  Assert-True (@($script:RequiredNodes).Count -eq 92) "exactly 92 required D02-B05 nodes"
  $dockerVer = Invoke-Native "docker version" "docker" @(
    "version", "--format", "{{.Server.Version}}")
  $script:DockerOk = $true
  Log-Line ("docker_server_version=" + $dockerVer.StdOut.Trim())
  Build-Manifest
  New-FrozenContext

  if ($PreflightOnly) {
    Log-Line "PREFLIGHT ONLY: no container, network, image, or database created"
    $script:PreflightOk = $true
  }
  if (-not $PreflightOnly) {

  # ---- candidate image (whitelist context, never the project dir) ----
  # The context is built ONLY from manifest entries: Dockerfile,
  # requirements.txt, alembic.ini, backend/app/**/*.py and
  # backend/alembic/** (py + script.py.mako). Unregistered files,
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
    elseif ($rel.StartsWith("backend/app/") -or $rel.StartsWith("backend/alembic/")) {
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
      ("d02b05.manifest.sha256=" + $script:ManifestHash),
      "--label", ("d02b05.run=" + $RunId),
      "-t", $CandidateImage, $ctx))
  $script:CandidateBuilt = $true
  $imgJson = (Invoke-Native "inspect candidate image" "docker" @(
    "image", "inspect", $CandidateImage)).StdOut
  $img = @(($imgJson | ConvertFrom-Json))[0]
  Log-Line ("image_entrypoint=" + ($img.Config.Entrypoint -join " "))
  Log-Line ("image_cmd=" + ($img.Config.Cmd -join " "))
  Log-Line ("image_workdir=" + $img.Config.WorkingDir)
  Assert-True ($img.Config.Labels.'d02b05.manifest.sha256' -eq `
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
    "build", "--label", ("d02b05.run=" + $RunId),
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
    "network", "create", "--label", ("d02b05.run=" + $RunId), $Network))
  $script:NetworkCreated = $true
  [void](Invoke-Native "start isolated postgres" "docker" @(
    "run", "-d", "--name", $PgContainer, "--network", $Network,
    "--label", ("d02b05.run=" + $RunId),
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
    ("D02B05_PG_TEST_URL=" + $pgTestUrl),
    ("D02B01_PG_TEST_URL=" + $pgTestUrl),
    "D02B05_DOCKER_ACCEPTANCE=1",
    "D02B01_DOCKER_ACCEPTANCE=1")
  $testCred = New-CredentialFile "test-cred.env" @(
    ("DATABASE_URL=" + $pgTestUrl),
    ("TEST_DATABASE_URL=" + $pgTestUrl),
    ("D02B05_PG_TEST_URL=" + $pgTestUrl),
    ("D02B01_PG_TEST_URL=" + $pgTestUrl),
    "D02B05_DOCKER_ACCEPTANCE=1",
    "D02B01_DOCKER_ACCEPTANCE=1",
    "D02B05_ACCEPTANCE_SCRIPT=/accept-script/D02-B05-Docker-PG-Acceptance.ps1",
    "D02B05_FROZEN_DIR=/accept-frozen",
    "D02B05_MANIFEST=/accept-manifest.txt")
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
  # Hash-verified acceptance script, read-only, for script-static tests.
  $scriptMount = (Join-Path $ProjectDir "docs/quant/d02/D02-B05-Docker-PG-Acceptance.ps1") + ":/accept-script/D02-B05-Docker-PG-Acceptance.ps1:ro"
  # R3: mount ONLY the hash-verified controlled frozen context
  # (verbatim locked-commit blob bytes), never the working tree.
  $frozenMount = $script:FrozenCtx + ":/accept-frozen:ro"
  $outDir = Join-Path $ControlDir "out"
  New-Item -ItemType Directory -Force -Path $outDir | Out-Null
  $outMount = $outDir + ":/accept-out"
  $script:JunitFile = Join-Path $outDir "junit.xml"

  function Invoke-Candidate {
    param([string]$Name, [string[]]$PyArgs, [string[]]$Mounts,
          [string]$Image = $CandidateImage,
          [string]$CredFile = $migCred)
    $runArgs = @("run", "--rm", "--network", $Network,
                 "--label", ("d02b05.run=" + $RunId),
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
  $r = Invoke-Candidate "identity D02B05_PG_TEST_URL" @(
    "/accept/identity.py", "D02B05_PG_TEST_URL", $PgTestDb) `
    @($helperMount) $TestImage $testCred
  Assert-True ($r.StdOut.Trim() -eq $PgTestDb) `
    "D02B05_PG_TEST_URL is exactly the isolated PG test db"
  [void](Invoke-Candidate "image source matches manifest" @(
    "/accept/verify_manifest.py", "/accept-manifest.txt", "image") `
    @($helperMount, $manifestMount))
  [void](Invoke-Candidate "pytest present in test image" @(
    "-m", "pytest", "--version") $null $TestImage $testCred)
  [void](Invoke-Candidate "mounted tests match manifest" @(
    "/accept/verify_manifest.py", "/accept-manifest.txt", "tests") `
    @($helperMount, $manifestMount, $testsMount, $scriptMount) $TestImage $testCred)

  # ---- migration roundtrip on the isolated migration DB only ----
  # 0023 -> head -> 0023 -> head. Head must be 0024 (B05).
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
  $d02Tables = "('quant2_source_lineage_versions','quant2_cross_source_evidence'," +
    "'quant2_conflict_governance_versions')"
  $n = Iso-Sql $TestDb (Get-Sql "table_count_in" @{ TABLES = $d02Tables })
  Assert-True ($n -eq "0") "no D02-B05 tables at 0023"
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
  Assert-True ($n -eq "0") "D02-B05 tables removed by downgrade to 0023"
  [void](Invoke-Candidate "alembic re-upgrade head" @(
    "-m", "alembic", "upgrade", "head") $null)
  $current = Invoke-Candidate "alembic current after roundtrip" @(
    "-m", "alembic", "current") $null
  Assert-True ($current.StdOut -match [regex]::Escape($Head)) `
    "alembic current is head after roundtrip"
  [void](Invoke-Candidate "alembic check after roundtrip" @(
    "-m", "alembic", "check") $null)

  # ---- D02-B05 schema contract vs real PG system catalog ----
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
  $pytestArgs = @("-m", "pytest") + $script:RequiredNodes + @(
    "-q", "-p", "no:cacheprovider",
    "--junitxml=/accept-out/junit.xml")
  [void](Invoke-Candidate "required D02-B05 tests" `
    $pytestArgs @($testsMount, $outMount, $scriptMount, $frozenMount, $manifestMount) $TestImage $testCred)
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
        "ps", "-a", "--filter", ("label=d02b05.run=" + $RunId),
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
  foreach ($d in @($script:BuildCtx, $script:TestCtx, $script:TestsCtx, $script:FrozenCtx)) {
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
      "network, images, credential files, build, tests and frozen contexts " +
      "cleaned and verified absent")
  } else {
    foreach ($e in $cleanupErrors) {
      Log-Line ("CLEANUP FAILED: " + $e)
    }
  }
}
if ($PreflightOnly) {
  if ($script:PreflightOk -and $script:CleanupOk) {
    Log-Line "D02B05_DOCKER_POSTGRESQL_PREFLIGHT_PASS"
    Log-Line ("log=" + $Log)
    Log-Line ("manifest=" + $script:ManifestFile + " manifest_sha256=" + $script:ManifestHash)
    exit 0
  }
  Log-Line "D02B05_DOCKER_POSTGRESQL_PREFLIGHT_FAIL"
  if ($script:Failure) { Log-Line ("failure=" + $script:Failure) }
  Log-Line ("log=" + $Log)
  exit 1
}
if ($script:MainOk -and $script:CleanupOk) {
  Log-Line "D02B05_DOCKER_POSTGRESQL_ACCEPTANCE_PASS"
  Log-Line ("log=" + $Log)
  Log-Line ("manifest=" + $script:ManifestFile +
    " manifest_sha256=" + $script:ManifestHash)
  Log-Line ("junit=" + $script:JunitFile)
  exit 0
}
Log-Line "D02B05_DOCKER_POSTGRESQL_ACCEPTANCE_FAIL"
if ($script:Failure) { Log-Line ("failure=" + $script:Failure) }
Log-Line ("log=" + $Log)
exit 1
