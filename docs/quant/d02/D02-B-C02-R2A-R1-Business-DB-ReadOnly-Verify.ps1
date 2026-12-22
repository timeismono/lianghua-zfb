# D02-B-C02-R2a-R1-P2 business-database READ-ONLY verification
# Owner PC, Windows PowerShell 5.1. ASCII only.
#
# Identity contract (P0-02): the business container is locked by
# EXACT Compose labels (project + service) AND the compose
# working_dir label AND database/user identity read back from
# the server. Image name is NEVER an identity criterion and
# there is NO single-postgres-container fallback: a unique but
# wrong container is an identity mismatch, not a candidate.
# Labels are read as structured JSON via docker inspect.
#
# Safety: read-only transactions + ROLLBACK + statement timeout;
# never starts services (API startup auto-migrates), never runs
# migrations, never writes, never removes volumes/containers,
# never prints credentials (psql uses the container's own env;
# .env is not read, compose config is not dumped).
#
# Final status is explicit (P1-04), never an unconditional
# success marker:
#   VERIFIED_READONLY | NOT_ACCESSIBLE | IDENTITY_MISMATCH |
#   VERSION_MISMATCH | SCHEMA_MISMATCH | QUERY_FAILED | PARTIAL
# Exit 0 only for VERIFIED_READONLY.
# The S02.1 figure 387,768 NAV rows belongs to a VM isolated
# database; its state stays NOT_ACCESSIBLE (not ASSET_LOST) and
# this script neither proves nor disproves it.
param(
  [string]$ProjectDir = "",
  [string]$ComposeProject = "lianghua-s023",
  [string]$ComposeService = "db",
  [string]$ExpectedDatabase = "private_fund_manager",
  [string]$ExpectedUser = "pfm",
  [string]$ExpectedAlembic = "0009_quant2_s023"
)
$ErrorActionPreference = "Stop"
# docker inspect emits UTF-8 JSON; decode it as such so Chinese
# working_dir labels (owner profile path) compare correctly.
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

if (-not $ProjectDir) {
  $ProjectDir = Join-Path $env:USERPROFILE "lianghua-s023-review"
}
$Stamp = Get-Date -Format "yyyyMMddHHmmss"
$LogBase = $env:LOCALAPPDATA
if (-not $LogBase) { $LogBase = $env:TEMP }
$LogDir = Join-Path $LogBase "lianghua-asset-verify"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Log = Join-Path $LogDir ("business-db-readonly-" + $Stamp + ".log")
function Log-Line($Text) {
  $line = "[" + (Get-Date -Format "HH:mm:ss") + "] " + $Text
  Write-Host $line
  [System.IO.File]::AppendAllText($Log, $line + "`r`n",
    (New-Object System.Text.UTF8Encoding($false)))
}
function Finish($Status, $Reason, $Code) {
  Log-Line ("BUSINESS_DB_AUDIT_STATUS=" + $Status)
  if ($Reason) { Log-Line ("reason=" + $Reason) }
  Log-Line "note=387768_nav_rows_s021_vm_isolated_db_state_NOT_ACCESSIBLE_not_asset_lost"
  Log-Line ("log=" + $Log)
  exit $Code
}
function Normalize-DirPath($PathText) {
  if (-not $PathText) { return "" }
  $full = $PathText
  try { $full = [System.IO.Path]::GetFullPath($PathText) } catch { }
  return $full.TrimEnd("\", "/")
}

Log-Line "D02-B-C02-R2A-R1-P2 business DB read-only verification"
Log-Line ("powershell_version=" + $PSVersionTable.PSVersion.ToString())
Log-Line ("expected_project=" + $ComposeProject +
          " expected_service=" + $ComposeService)
Log-Line ("expected_database=" + $ExpectedDatabase +
          " expected_user=" + $ExpectedUser +
          " expected_alembic=" + $ExpectedAlembic)
$ProjectDir = Normalize-DirPath $ProjectDir
Log-Line ("project_dir=" + $ProjectDir)
if (-not (Test-Path -LiteralPath $ProjectDir)) {
  Finish "NOT_ACCESSIBLE" "project_dir_not_found" 2
}

# ---- 1. Structured container discovery (JSON labels) ----
try {
  $containerIds = @(& docker ps -aq)
} catch {
  Finish "NOT_ACCESSIBLE" "docker_not_in_path_or_unavailable" 2
}
if ($LASTEXITCODE -ne 0) {
  Finish "NOT_ACCESSIBLE" "docker_unavailable_or_daemon_stopped" 2
}
$postgresCandidates = @()
$labelCandidates = @()
foreach ($cid in $containerIds) {
  if (-not $cid) { continue }
  $inspectRaw = @(& docker inspect $cid)
  if ($LASTEXITCODE -ne 0) { continue }
  try {
    $inspectObj = ($inspectRaw -join "`n") | ConvertFrom-Json
  } catch {
    Finish "NOT_ACCESSIBLE" "docker_inspect_json_unparseable" 2
  }
  if ($inspectObj -is [System.Array]) { $inspectObj = $inspectObj[0] }
  $cfg = $inspectObj.Config
  $labelsObj = $null
  if ($cfg) { $labelsObj = $cfg.Labels }
  $labelProject = ""; $labelService = ""; $labelWorkDir = ""
  if ($labelsObj) {
    $labelProject = [string]$labelsObj."com.docker.compose.project"
    $labelService = [string]$labelsObj."com.docker.compose.service"
    $labelWorkDir = [string]$labelsObj."com.docker.compose.project.working_dir"
  }
  $entry = [pscustomobject]@{
    Id = [string]$inspectObj.Id
    Name = ([string]$inspectObj.Name).TrimStart("/")
    Image = if ($cfg) { [string]$cfg.Image } else { "" }
    Running = [bool]$inspectObj.State.Running
    LabelProject = $labelProject
    LabelService = $labelService
    LabelWorkDir = Normalize-DirPath $labelWorkDir
  }
  if ($entry.Image -match "postgres") {
    $postgresCandidates += $entry
  }
  if ($labelProject -eq $ComposeProject -and
      $labelService -eq $ComposeService) {
    $labelCandidates += $entry
  }
}
Log-Line ("postgres_image_containers=" + $postgresCandidates.Count +
          " (diagnostic only, never identity)")
foreach ($candEntry in $postgresCandidates) {
  Log-Line ("postgres_candidate name=" + $candEntry.Name +
            " running=" + $candEntry.Running +
            " label_project=" + $candEntry.LabelProject +
            " label_service=" + $candEntry.LabelService +
            " working_dir=" + $candEntry.LabelWorkDir)
}
if ($labelCandidates.Count -eq 0) {
  Finish "IDENTITY_MISMATCH" `
    "no_container_with_exact_compose_project_service_labels" 2
}
if ($labelCandidates.Count -gt 1) {
  Finish "IDENTITY_MISMATCH" `
    "multiple_containers_with_exact_compose_labels" 2
}
$DbContainerEntry = $labelCandidates[0]
if (-not $DbContainerEntry.LabelWorkDir) {
  Finish "IDENTITY_MISMATCH" "working_dir_label_missing" 2
}
if ($DbContainerEntry.LabelWorkDir -ine $ProjectDir) {
  Finish "IDENTITY_MISMATCH" `
    ("working_dir_label_mismatch label=" +
     $DbContainerEntry.LabelWorkDir) 2
}
if (-not $DbContainerEntry.Running) {
  Finish "NOT_ACCESSIBLE" `
    "business_db_container_stopped_do_not_start_from_this_script" 2
}
$DbContainer = $DbContainerEntry.Name
Log-Line ("db_container=" + $DbContainer +
          " image=" + $DbContainerEntry.Image +
          " identity=compose_labels+working_dir_verified")

function Invoke-ReadOnlySql($Sql) {
  $sqlOut = $Sql | & docker exec -i $DbContainer sh -c `
    'psql -v ON_ERROR_STOP=1 -At -F "|" -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
  if ($LASTEXITCODE -ne 0) { return $null }
  return @($sqlOut)
}

# ---- 2. Database identity read-back (before any counting) ----
$identitySql = @"
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT 'IDENTITY|' || current_database() || '|' || current_user;
ROLLBACK;
"@
$identityRows = Invoke-ReadOnlySql $identitySql
if ($null -eq $identityRows) {
  Finish "QUERY_FAILED" "identity_query_failed" 2
}
$actualDatabase = ""; $actualUser = ""
foreach ($rowLine in $identityRows) {
  Log-Line $rowLine
  $fields = $rowLine -split "\|"
  if ($fields.Count -ge 3 -and $fields[0] -eq "IDENTITY") {
    $actualDatabase = $fields[1]; $actualUser = $fields[2]
  }
}
if ($actualDatabase -ne $ExpectedDatabase -or
    $actualUser -ne $ExpectedUser) {
  Finish "IDENTITY_MISMATCH" `
    ("database_user_mismatch actual_database=" + $actualDatabase +
     " actual_user=" + $actualUser) 2
}

# ---- 3. Schema discovery, then counts for discovered tables ----
$discoverSql = @"
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT 'TABLE|' || table_name FROM information_schema.tables
 WHERE table_schema = 'public' ORDER BY table_name;
SELECT 'COLUMN|' || table_name || '|' || column_name
  FROM information_schema.columns
 WHERE table_schema = 'public'
   AND table_name IN ('quant2_funds','quant2_fund_nav',
     'quant2_fund_holdings','quant2_news_items',
     'quant2_news_entity_links','alembic_version')
 ORDER BY table_name, ordinal_position;
ROLLBACK;
"@
$foundRows = Invoke-ReadOnlySql $discoverSql
if ($null -eq $foundRows) {
  Finish "QUERY_FAILED" "schema_discovery_failed" 2
}
$tableSet = @{}; $columnSet = @{}
foreach ($rowLine in $foundRows) {
  Log-Line $rowLine
  $fields = $rowLine -split "\|"
  if ($fields[0] -eq "TABLE") { $tableSet[$fields[1]] = $true }
  if ($fields[0] -eq "COLUMN") {
    if (-not $columnSet.ContainsKey($fields[1])) {
      $columnSet[$fields[1]] = @{}
    }
    $columnSet[$fields[1]][$fields[2]] = $true
  }
}
$requiredTables = @("alembic_version", "quant2_funds",
                    "quant2_fund_nav")
$optionalTables = @("quant2_fund_holdings", "quant2_news_items",
                    "quant2_news_entity_links")
$missingRequired = @($requiredTables | Where-Object {
  -not $tableSet.ContainsKey($_) })
$missingOptional = @($optionalTables | Where-Object {
  -not $tableSet.ContainsKey($_) })
foreach ($missingName in $missingRequired) {
  Log-Line ("REQUIRED_TABLE_MISSING|" + $missingName)
}
foreach ($missingName in $missingOptional) {
  Log-Line ("OPTIONAL_TABLE_MISSING|" + $missingName)
}

$countQueries = @()
$countQueries += "SELECT 'DB_SIZE|' || pg_size_pretty(pg_database_size(current_database()));"
$actualAlembic = ""
if ($tableSet.ContainsKey("alembic_version")) {
  $countQueries += "SELECT 'ALEMBIC|' || COALESCE(string_agg(version_num, ','), 'EMPTY') FROM alembic_version;"
}
foreach ($tableName in @("quant2_funds", "quant2_fund_nav",
                         "quant2_fund_holdings",
                         "quant2_news_items",
                         "quant2_news_entity_links")) {
  if ($tableSet.ContainsKey($tableName)) {
    $countQueries += ("SELECT 'COUNT|" + $tableName +
                      "|' || count(*) FROM " + $tableName + ";")
  }
}
if ($tableSet.ContainsKey("quant2_funds") -and
    $columnSet.ContainsKey("quant2_funds") -and
    $columnSet["quant2_funds"].ContainsKey("code") -and
    $columnSet["quant2_funds"].ContainsKey("name")) {
  $countQueries += ("SELECT 'FUNDS_DETAIL|distinct_code=' || " +
    "count(DISTINCT code) || '|missing_name=' || " +
    "count(*) FILTER (WHERE name IS NULL OR name = '') " +
    "FROM quant2_funds;")
}
$countSql = "BEGIN TRANSACTION READ ONLY;`n" +
  "SET LOCAL statement_timeout = '60s';`n" +
  ($countQueries -join "`n") + "`nROLLBACK;`n"
$countRows = Invoke-ReadOnlySql $countSql
if ($null -eq $countRows) {
  Finish "QUERY_FAILED" "count_query_failed" 2
}
foreach ($rowLine in $countRows) {
  Log-Line $rowLine
  $fields = $rowLine -split "\|", 2
  if ($fields.Count -ge 2 -and $fields[0] -eq "ALEMBIC") {
    $actualAlembic = $fields[1]
  }
}
Log-Line ("REFERENCE alembic=" + $ExpectedAlembic +
          " funds_unique=30915 nav=0 (reported, compare only)")

# ---- 4. Explicit final status (never unconditional) ----
if ($missingRequired.Count -gt 0) {
  Finish "SCHEMA_MISMATCH" `
    ("missing_required_tables=" + ($missingRequired -join ",")) 2
}
if ($actualAlembic -ne $ExpectedAlembic) {
  Finish "VERSION_MISMATCH" `
    ("actual_alembic=" + $actualAlembic +
     " expected_alembic=" + $ExpectedAlembic +
     " do_not_migrate_from_this_script") 2
}
$missingColumns = @()
if ($tableSet.ContainsKey("quant2_funds")) {
  foreach ($colName in @("code", "name")) {
    if (-not $columnSet.ContainsKey("quant2_funds") -or
        -not $columnSet["quant2_funds"].ContainsKey($colName)) {
      $missingColumns += ("quant2_funds." + $colName)
    }
  }
}
if ($missingColumns.Count -gt 0) {
  Finish "SCHEMA_MISMATCH" `
    ("missing_required_columns=" + ($missingColumns -join ",")) 2
}
if ($missingOptional.Count -gt 0) {
  Finish "PARTIAL" `
    ("missing_optional_tables=" + ($missingOptional -join ",")) 2
}
Finish "VERIFIED_READONLY" `
  "identity_schema_version_and_counts_verified_readonly" 0
