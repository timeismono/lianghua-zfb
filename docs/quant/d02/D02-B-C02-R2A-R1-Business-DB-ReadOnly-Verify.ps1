# D02-B-C02-R2A-R1 business-database READ-ONLY asset verification
# Owner PC, Windows PowerShell 5.1. ASCII only.
#
# Purpose: measure what the owner business database actually
# contains today (fund archive / NAV / holdings / news counts and
# Alembic version) so the 30,915 / NAV 0 record can be upgraded
# from "reported" to "measured". The S02.1 figure 387,768 NAV
# rows belongs to a VM isolated database, NOT this business
# database; its current state is NOT_ACCESSIBLE (not ASSET_LOST)
# and this script neither proves nor disproves it.
#
# Safety contract (hard):
# - Discovery first: locate the project directory, compose file
#   and the ALREADY RUNNING postgres container; discover tables
#   and columns from information_schema before counting anything.
#   No table or column name is assumed to exist.
# - Read-only only: every query runs inside BEGIN TRANSACTION
#   READ ONLY with a statement timeout, then ROLLBACK.
# - This script never starts any service (in particular never
#   the API, whose startup auto-runs Alembic migrations), never
#   runs migrations, never writes data, never removes volumes
#   or containers. If the db container is not running, it stops
#   and reports; starting it is an owner decision.
# - Credentials are never printed: psql runs inside the container
#   using the container's own environment; this script does not
#   read .env, does not dump compose config, and does not log
#   environment variables.
#
# Expected reference values (repo evidence, to compare, not to
# "fix"): Alembic 0009 reported (0010/0011 unreported), fund
# archive 30,915 unique codes / 0 missing names, business NAV 0,
# holdings 268 (restore count), news 40, news links 97.
param(
  [string]$ProjectDir = "",
  [string]$ComposeFile = ""
)
$ErrorActionPreference = "Stop"

$Stamp = Get-Date -Format "yyyyMMddHHmmss"
$LogDir = Join-Path $env:LOCALAPPDATA "lianghua-asset-verify"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Log = Join-Path $LogDir ("business-db-readonly-" + $Stamp + ".log")
function Log-Line($Text) {
  $line = "[" + (Get-Date -Format "HH:mm:ss") + "] " + $Text
  Write-Host $line
  Add-Content -Path $Log -Encoding ASCII -Value $line
}
function Fail($Text) {
  Log-Line ("FAIL: " + $Text)
  Log-Line ("log=" + $Log)
  exit 1
}

Log-Line "D02-B-C02-R2A-R1 business DB read-only verification"
Log-Line ("powershell_version=" + $PSVersionTable.PSVersion.ToString())

# ---- 1. Discover project directory (never create anything) ----
if (-not $ProjectDir) {
  foreach ($cand in @(
      (Join-Path $env:USERPROFILE "lianghua-s023"),
      (Join-Path $env:USERPROFILE "lianghua-s023-review"))) {
    if (Test-Path $cand) { $ProjectDir = $cand; break }
  }
}
if (-not $ProjectDir -or -not (Test-Path $ProjectDir)) {
  Fail "project dir not found; pass -ProjectDir <business stack dir>"
}
$ProjectDir = $ProjectDir.TrimEnd("\")
Log-Line ("project_dir=" + $ProjectDir)

# ---- 2. Discover compose file (read names only, never config) ----
if (-not $ComposeFile) {
  foreach ($name in @("compose.s023.local.yml", "compose.s023.yml",
                      "docker-compose.yml", "compose.yml",
                      "docker-compose.yaml", "compose.yaml")) {
    $p = Join-Path $ProjectDir $name
    if (Test-Path $p) { $ComposeFile = $p; break }
  }
}
if ($ComposeFile) {
  Log-Line ("compose_file=" + $ComposeFile)
} else {
  Log-Line "compose_file=NONE_FOUND (container discovery only)"
}

# ---- 3. Discover the already-running postgres container ----
# Match by compose working-dir label when available; otherwise a
# single running postgres container. Zero or multiple matches:
# stop and report. Nothing is started by this script.
$rows = @(& docker ps --format "{{.Names}}|{{.Image}}|{{.Labels}}")
if ($LASTEXITCODE -ne 0) { Fail "docker ps failed (Docker Desktop running?)" }
$matches = @()
foreach ($row in $rows) {
  $parts = $row -split "\|", 3
  if ($parts.Count -lt 2) { continue }
  $name = $parts[0]; $image = $parts[1]
  $labels = if ($parts.Count -ge 3) { $parts[2] } else { "" }
  if ($image -notmatch "postgres") { continue }
  $wd = ""
  foreach ($lab in ($labels -split ",")) {
    if ($lab -match "^com\.docker\.compose\.project\.working_dir=(.+)$") {
      $wd = $Matches[1].TrimEnd("\")
    }
  }
  $matches += [pscustomobject]@{ Name = $name; Image = $image; WorkDir = $wd }
}
$chosen = @($matches | Where-Object {
  $_.WorkDir -and ($_.WorkDir -ieq $ProjectDir) })
if ($chosen.Count -eq 0 -and $matches.Count -eq 1) { $chosen = $matches }
if ($chosen.Count -ne 1) {
  foreach ($m in $matches) {
    Log-Line ("candidate_container=" + $m.Name + " image=" + $m.Image +
              " working_dir=" + $m.WorkDir)
  }
  Fail ("expected exactly 1 running postgres container for this " +
        "project, found " + $chosen.Count +
        "; do not start services from this script - report back")
}
$DbContainer = $chosen[0].Name
Log-Line ("db_container=" + $DbContainer + " image=" + $chosen[0].Image)

function Invoke-ReadOnlySql($Sql) {
  # psql inside the container, using the container's own env.
  # The SQL is wrapped in a read-only transaction by the caller.
  $out = $Sql | & docker exec -i $DbContainer sh -c `
    'psql -v ON_ERROR_STOP=1 -At -F "|" -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
  if ($LASTEXITCODE -ne 0) {
    Fail "read-only psql failed; report the error above verbatim"
  }
  return @($out)
}

# ---- 4. Discover schema first (tables + columns) ----
$discover = @"
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT 'DB|' || current_database() || '|' || version();
SELECT 'TABLE|' || table_name FROM information_schema.tables
 WHERE table_schema = 'public' ORDER BY table_name;
SELECT 'COLUMN|' || table_name || '|' || column_name
  FROM information_schema.columns
 WHERE table_schema = 'public'
   AND table_name IN ('quant2_funds','quant2_fund_nav',
     'quant2_fund_holdings','quant2_news_items',
     'quant2_news_entity_links','quant2_fund_profile_versions',
     'quant2_fund_nav_versions','alembic_version')
 ORDER BY table_name, ordinal_position;
ROLLBACK;
"@
$found = Invoke-ReadOnlySql $discover
$tables = @{}; $columns = @{}
foreach ($line in $found) {
  Log-Line $line
  $f = $line -split "\|"
  if ($f[0] -eq "TABLE") { $tables[$f[1]] = $true }
  if ($f[0] -eq "COLUMN") {
    if (-not $columns.ContainsKey($f[1])) { $columns[$f[1]] = @{} }
    $columns[$f[1]][$f[2]] = $true
  }
}

# ---- 5. Read-only counts for DISCOVERED tables only ----
$queries = @()
$queries += "SELECT 'DB_SIZE|' || pg_size_pretty(pg_database_size(current_database()));"
if ($tables.ContainsKey("alembic_version")) {
  $queries += "SELECT 'ALEMBIC|' || COALESCE(string_agg(version_num, ','), 'EMPTY') FROM alembic_version;"
} else {
  Log-Line "ALEMBIC|TABLE_MISSING"
}
foreach ($t in @("quant2_funds", "quant2_fund_nav",
                  "quant2_fund_holdings", "quant2_news_items",
                  "quant2_news_entity_links",
                  "quant2_fund_profile_versions",
                  "quant2_fund_nav_versions")) {
  if ($tables.ContainsKey($t)) {
    $queries += ("SELECT 'COUNT|" + $t + "|' || count(*) FROM " + $t + ";")
  } else {
    Log-Line ("COUNT|" + $t + "|TABLE_MISSING")
  }
}
# Column-level detail only where discovery proved the columns.
if ($tables.ContainsKey("quant2_funds") -and
    $columns["quant2_funds"].ContainsKey("code") -and
    $columns["quant2_funds"].ContainsKey("name")) {
  $queries += ("SELECT 'FUNDS_DETAIL|distinct_code=' || " +
    "count(DISTINCT code) || '|missing_name=' || " +
    "count(*) FILTER (WHERE name IS NULL OR name = '') " +
    "FROM quant2_funds;")
}
if ($tables.ContainsKey("quant2_fund_nav") -and
    $columns["quant2_fund_nav"].ContainsKey("fund_code") -and
    $columns["quant2_fund_nav"].ContainsKey("nav_date")) {
  $queries += ("SELECT 'NAV_DETAIL|distinct_funds=' || " +
    "count(DISTINCT fund_code) || '|min_date=' || " +
    "COALESCE(min(nav_date)::text, 'NULL') || '|max_date=' || " +
    "COALESCE(max(nav_date)::text, 'NULL') FROM quant2_fund_nav;")
}
$countSql = "BEGIN TRANSACTION READ ONLY;`n" +
  "SET LOCAL statement_timeout = '60s';`n" +
  ($queries -join "`n") + "`nROLLBACK;`n"
foreach ($line in (Invoke-ReadOnlySql $countSql)) { Log-Line $line }

Log-Line "REFERENCE alembic=0009(reported) funds_unique=30915 nav=0 holdings=268 news=40 links=97"
Log-Line "NOTE 387768 NAV rows = S02.1 VM isolated DB, NOT business DB; state NOT_ACCESSIBLE, not ASSET_LOST"
Log-Line "Any deviation: record and report, do not repair from this script."
Log-Line "BUSINESS_DB_READONLY_VERIFY_DONE"
Log-Line ("log=" + $Log)
exit 0
