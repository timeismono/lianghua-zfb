# D02-B-C02-R2a-R1-P2 + W1 business-database READ-ONLY
# verification. Owner PC, Windows PowerShell 5.1. ASCII only.
#
# Identity contract (P0-02): the business container is locked by
# EXACT Compose labels (project + service) AND the compose
# working_dir label AND database/user identity read back from
# the server. Image name is NEVER an identity criterion and
# there is NO single-postgres-container fallback: a unique but
# wrong container is an identity mismatch, not a candidate.
# Labels are read as structured JSON via docker inspect.
#
# W1 quoting contract (root cause of the owner-PC SelfTest
# failure "'-U' is not recognized"): the old transport piped
# SQL into a container shell whose single argument embedded
# double quotes around a pipe separator and around the two
# container environment expansions for user and database.
# Windows PowerShell 5.1 legacy native-argument passing wraps an
# argument containing spaces in double quotes WITHOUT escaping
# the embedded double quotes. When docker resolves to a .cmd
# shim, cmd.exe then re-parses the raw command line, the quote
# before the pipe closes, and "|" becomes a cmd pipe operator:
# the right-hand side (-U ...) is executed as a cmd command.
# Against docker.exe the same mangling strips the quotes, so
# the container sh sees an unquoted pipe and splits likewise.
# W1 eliminates the ambiguity instead of adding more escaping:
# - No PowerShell pipeline into a native command, no container
#   shell, no
#   argument containing a space, quote, pipe, dollar sign or
#   any cmd metacharacter. Every docker argument must match a
#   strict safe-argv whitelist or the call fails closed before
#   any process starts.
# - docker is resolved once via Get-Command. A .exe is started
#   directly with ProcessStartInfo (no shell at all). A .cmd or
#   .bat shim (SelfTest only) is started via cmd.exe /c with the
#   shim path quoted exactly once; the remaining arguments are
#   whitelist-safe, so cmd has nothing to re-interpret. Any
#   other command type fails closed.
# - SQL travels only as UTF-8 (no BOM) bytes on stdin. Pipes
#   and quotes inside SQL are data, never argv.
# - Container POSTGRES_USER / POSTGRES_DB are read with
#   printenv (names only; the password variable is never read,
#   printed or passed) and validated as plain identifiers
#   before use as -U / -d values. Identity is still proven by
#   current_database()/current_user read-back.
# - psql -At uses its default field separator "|", so no -F
#   pipe argument exists at all.
# - stdout and stderr are captured separately as raw bytes and
#   decoded as UTF-8. stderr is always logged (never swallowed,
#   never a PowerShell NativeCommandError); only the exit code
#   and the timeout decide success. Unexpected exceptions end
#   in an explicit QUERY_FAILED status, never a bare stack.
#
# Safety: read-only transactions + ROLLBACK + statement timeout;
# never starts services (API startup auto-migrates), never runs
# migrations, never writes, never removes volumes/containers,
# never prints credentials (.env is not read, compose config is
# not dumped).
#
# Alembic version contract (owner business DB measured
# 0011_quant2_s023e vs the stale 0009 expectation,
# VERSION_MISMATCH exit 2, counts 30915/0/268/40/97):
# the expected version is an EXPLICIT ALLOW SET with a
# per-version schema contract, never a bare string swap.
# Migration chain is linear and additive (source-checked):
# 0009_quant2_s023 creates the news tables; 0010 adds
# quant2_fund_holdings raw_security_code/market/exchange/
# security_id; 0011 adds quant2_news_fetch_runs
# retry_count/failure_reason, quant2_news_items
# available_at_basis/ingestion_mode, quant2_news_events
# direction/intensity and creates
# quant2_news_fund_impacts. None of 0010/0011 touches
# quant2_funds/quant2_fund_nav. Each allowed version must
# prove its cumulative added tables/columns exist in the
# discovery rows; a version row claiming 0011 without the
# 0011 schema is SCHEMA_MISMATCH, and any version outside
# the allow set is VERSION_MISMATCH. -ExpectedAlembic may
# only NARROW the set to one allowed version (the business
# DB acceptance run locks 0011_quant2_s023e); it can never
# widen the set to an unknown version.
#
# Final status is explicit (P1-04), never an unconditional
# success marker, and printed exactly once:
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
  [string]$ExpectedAlembic = "",
  [int]$DockerTimeoutSec = 90
)
$ErrorActionPreference = "Stop"
# docker inspect emits UTF-8 JSON; decode it as such so Chinese
# working_dir labels (owner profile path) compare correctly.
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
# Per-version cumulative schema contract (see header).
# 0009 keeps the legacy base contract (required tables +
# funds.code/name; optional asset tables absent = PARTIAL,
# never VERIFIED). 0010/0011 additionally require every
# table/column their migrations added, cumulatively.
$script:AlembicContracts = @{
  "0009_quant2_s023" = @{
    Tables = @()
    Columns = @{}
  }
  "0010_quant2_s023d" = @{
    Tables = @()
    Columns = @{
      "quant2_fund_holdings" = @(
        "raw_security_code", "market", "exchange",
        "security_id")
    }
  }
  "0011_quant2_s023e" = @{
    Tables = @("quant2_news_fund_impacts")
    Columns = @{
      "quant2_fund_holdings" = @(
        "raw_security_code", "market", "exchange",
        "security_id")
      "quant2_news_items" = @(
        "available_at_basis", "ingestion_mode")
      "quant2_news_fetch_runs" = @(
        "retry_count", "failure_reason")
      "quant2_news_events" = @(
        "direction", "intensity")
      "quant2_news_fund_impacts" = @(
        "id", "news_id", "fund_code", "security_id",
        "industry", "direction", "impact_score",
        "confidence", "signal_eligible", "components",
        "signal_created_at", "available_at",
        "available_at_basis", "execution_date",
        "confirm_date", "calendar_basis", "model_name",
        "model_version", "created_at")
    }
  }
}
$script:AllowedAlembic = @(
  "0009_quant2_s023", "0010_quant2_s023d",
  "0011_quant2_s023e")

if (-not $ProjectDir) {
  $ProjectDir = Join-Path $env:USERPROFILE "lianghua-s023-review"
}
$Stamp = Get-Date -Format "yyyyMMddHHmmss"
$LogBase = $env:LOCALAPPDATA
if (-not $LogBase) { $LogBase = $env:TEMP }
$LogDir = Join-Path $LogBase "lianghua-asset-verify"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
# GUID in the name: rapid or concurrent runs in the same second
# never share a log file. Log-Line only appends, so an earlier
# run's log is never cleared or overwritten by a later run.
$LogGuid = [System.Guid]::NewGuid().ToString("N")
$Log = Join-Path $LogDir ("business-db-readonly-" + $Stamp +
  "-" + $LogGuid + ".log")
$script:Finished = $false
function Log-Line($Text) {
  $line = "[" + (Get-Date -Format "HH:mm:ss") + "] " + $Text
  Write-Host $line
  [System.IO.File]::AppendAllText($Log, $line + "`r`n",
    (New-Object System.Text.UTF8Encoding($false)))
}
function Finish($Status, $Reason, $Code) {
  if ($script:Finished) { return }
  $script:Finished = $true
  Log-Line ("BUSINESS_DB_AUDIT_STATUS=" + $Status)
  if ($Reason) { Log-Line ("reason=" + $Reason) }
  Log-Line "note=387768_nav_rows_s021_vm_isolated_db_state_NOT_ACCESSIBLE_not_asset_lost"
  Log-Line ("log=" + $Log)
  exit $Code
}
trap {
  $trapType = $_.Exception.GetType().Name
  $trapMsg = [string]$_.Exception.Message
  try {
    Log-Line ("unexpected_error=" + $trapType + ": " + $trapMsg)
  } catch { }
  Finish "QUERY_FAILED" "unexpected_exception" 2
  exit 2
}
function Normalize-DirPath($PathText) {
  if (-not $PathText) { return "" }
  $full = $PathText
  try { $full = [System.IO.Path]::GetFullPath($PathText) } catch { }
  return $full.TrimEnd("\", "/")
}
function Test-SafeDockerArg($Arg) {
  if ($null -eq $Arg) { return $false }
  $text = [string]$Arg
  if ($text -match '^-[A-Za-z]+$') { return $true }
  # No comma: comma, semicolon, space and tab are cmd.exe
  # batch parameter delimiters and would silently split an
  # argument for a .cmd target. Equals is admitted only
  # for the fixed psql ON_ERROR_STOP=1 argument, whose
  # split into two batch parameters the SelfTest shim
  # checks token by token; no other call site uses it.
  return ($text -match '^[A-Za-z0-9_][A-Za-z0-9_.\-:/=+@]*$')
}
function Resolve-DockerCommand {
  $found = @(Get-Command docker -All -CommandType Application -ErrorAction SilentlyContinue)
  if ($found.Count -eq 0) { return $null }
  $src = [string]$found[0].Source
  if (-not $src) { $src = [string]$found[0].Path }
  if (-not $src) { return $null }
  $ext = [System.IO.Path]::GetExtension($src).ToLowerInvariant()
  if ($ext -eq ".exe") {
    return [pscustomobject]@{ Path = $src; Type = "exe" }
  }
  if ($ext -eq ".cmd" -or $ext -eq ".bat") {
    # A batch path containing % or a quote cannot be handed to
    # cmd.exe unambiguously; fail closed instead of guessing.
    if ($src.Contains("%") -or $src.Contains('"')) { return $null }
    return [pscustomobject]@{ Path = $src; Type = "batch" }
  }
  return $null
}
$script:DockerCommand = $null
function Invoke-DockerProcess {
  param(
    [string[]]$Arguments,
    [string]$StdinText = "",
    [int]$TimeoutSec = 90
  )
  foreach ($arg in $Arguments) {
    if (-not (Test-SafeDockerArg $arg)) {
      return [pscustomobject]@{
        ExitCode = -2; StdOut = ""; TimedOut = $false
        StdErr = "unsafe_docker_argument_rejected" }
    }
  }
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $joinedArgs = ($Arguments -join " ")
  if ($script:DockerCommand.Type -eq "exe") {
    $psi.FileName = $script:DockerCommand.Path
    $psi.Arguments = $joinedArgs
  } else {
    $cmdExe = $env:ComSpec
    if (-not $cmdExe -or -not (Test-Path -LiteralPath $cmdExe)) {
      $cmdExe = Join-Path $env:SystemRoot "System32\cmd.exe"
    }
    $psi.FileName = $cmdExe
    $psi.Arguments = '/c ""' + $script:DockerCommand.Path +
      '" ' + $joinedArgs + '"'
  }
  $psi.UseShellExecute = $false
  $psi.RedirectStandardInput = $true
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.CreateNoWindow = $true
  $proc = New-Object System.Diagnostics.Process
  $proc.StartInfo = $psi
  try {
    [void]$proc.Start()
  } catch {
    return [pscustomobject]@{
      ExitCode = -3; StdOut = ""; TimedOut = $false
      StdErr = ("docker_start_failed: " + $_.Exception.Message) }
  }
  $outStream = New-Object System.IO.MemoryStream
  $errStream = New-Object System.IO.MemoryStream
  $outTask = $proc.StandardOutput.BaseStream.CopyToAsync($outStream)
  $errTask = $proc.StandardError.BaseStream.CopyToAsync($errStream)
  try {
    if ($StdinText) {
      $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
      $stdinBytes = $utf8NoBom.GetBytes($StdinText)
      $proc.StandardInput.BaseStream.Write(
        $stdinBytes, 0, $stdinBytes.Length)
      $proc.StandardInput.BaseStream.Flush()
    }
  } catch {
    # Broken stdin pipe: the exit code below decides; stderr is
    # still captured and logged by the caller.
  } finally {
    try { $proc.StandardInput.Close() } catch { }
  }
  $timedOut = $false
  if (-not $proc.WaitForExit($TimeoutSec * 1000)) {
    $timedOut = $true
    try { $proc.Kill() } catch { }
    try { [void]$proc.WaitForExit(5000) } catch { }
  }
  try {
    [void][System.Threading.Tasks.Task]::WaitAll(
      @($outTask, $errTask), 5000)
  } catch { }
  $exitCode = -1
  try { $exitCode = $proc.ExitCode } catch { $exitCode = -1 }
  if ($timedOut) { $exitCode = -1 }
  $utf8 = [System.Text.Encoding]::UTF8
  $stdout = $utf8.GetString($outStream.ToArray())
  $stderr = $utf8.GetString($errStream.ToArray())
  $outStream.Dispose(); $errStream.Dispose(); $proc.Dispose()
  return [pscustomobject]@{
    ExitCode = $exitCode; StdOut = $stdout
    StdErr = $stderr; TimedOut = $timedOut }
}
function Invoke-DockerLogged {
  param(
    [string]$Name,
    [string[]]$Arguments,
    [string]$StdinText = ""
  )
  $result = Invoke-DockerProcess -Arguments $Arguments `
    -StdinText $StdinText -TimeoutSec $DockerTimeoutSec
  foreach ($errLine in ($result.StdErr -split "`r?`n")) {
    if ($errLine.Trim() -ne "") {
      Log-Line ("docker_stderr[" + $Name + "]: " + $errLine)
    }
  }
  if ($result.TimedOut) {
    Log-Line ("docker_timeout step=" + $Name +
      " timeout_sec=" + $DockerTimeoutSec)
  } elseif ($result.ExitCode -ne 0) {
    Log-Line ("docker_exit step=" + $Name +
      " exit_code=" + $result.ExitCode)
  }
  return $result
}
function Split-OutputLines($Text) {
  $lines = @()
  foreach ($line in ([string]$Text -split "`r?`n")) {
    if ($line -ne "") { $lines += $line }
  }
  return ,$lines
}

Log-Line "D02-B-C02-R2A-R1-P2-W1 business DB read-only verification"
Log-Line ("powershell_version=" + $PSVersionTable.PSVersion.ToString())
Log-Line ("expected_project=" + $ComposeProject +
          " expected_service=" + $ComposeService)
Log-Line ("expected_database=" + $ExpectedDatabase +
          " expected_user=" + $ExpectedUser)
Log-Line ("allowed_alembic_set=" +
          ($script:AllowedAlembic -join ","))
Log-Line ("expected_alembic=" +
          $(if ($ExpectedAlembic) { $ExpectedAlembic }
            else { "any_allowed" }))
if ($ExpectedAlembic -and
    -not $script:AlembicContracts.ContainsKey(
      $ExpectedAlembic)) {
  Finish "VERSION_MISMATCH" `
    ("expected_alembic_not_in_allowed_set expected_alembic=" +
     $ExpectedAlembic +
     " do_not_migrate_from_this_script") 2
}
if ($DockerTimeoutSec -lt 5 -or $DockerTimeoutSec -gt 600) {
  Finish "NOT_ACCESSIBLE" "invalid_docker_timeout" 2
}
$ProjectDir = Normalize-DirPath $ProjectDir
Log-Line ("project_dir=" + $ProjectDir)
if (-not (Test-Path -LiteralPath $ProjectDir)) {
  Finish "NOT_ACCESSIBLE" "project_dir_not_found" 2
}
$script:DockerCommand = Resolve-DockerCommand
if ($null -eq $script:DockerCommand) {
  Finish "NOT_ACCESSIBLE" `
    "docker_command_not_found_or_unsupported_type" 2
}
Log-Line ("docker_command_type=" + $script:DockerCommand.Type +
  " docker_command_name=" +
  [System.IO.Path]::GetFileName($script:DockerCommand.Path))
Log-Line "sql_transport=utf8_stdin_safe_argv_no_shell"

# ---- 1. Structured container discovery (JSON labels) ----
$psResult = Invoke-DockerLogged "ps" @("ps", "-aq")
if ($psResult.ExitCode -ne 0) {
  Finish "NOT_ACCESSIBLE" "docker_unavailable_or_daemon_stopped" 2
}
$containerIds = Split-OutputLines $psResult.StdOut
$postgresCandidates = @()
$labelCandidates = @()
foreach ($cidRaw in $containerIds) {
  $cid = $cidRaw.Trim()
  if (-not $cid) { continue }
  $inspectResult = Invoke-DockerLogged "inspect" @("inspect", $cid)
  if ($inspectResult.ExitCode -ne 0) { continue }
  try {
    $inspectObj = $inspectResult.StdOut | ConvertFrom-Json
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
if (-not (Test-SafeDockerArg $DbContainer)) {
  Finish "IDENTITY_MISMATCH" "container_name_unsafe" 2
}
Log-Line ("db_container=" + $DbContainer +
          " image=" + $DbContainerEntry.Image +
          " identity=compose_labels+working_dir_verified")

# ---- 1b. Container env user/db (names only, never password) ----
function Get-ContainerEnvValue($EnvName) {
  $envResult = Invoke-DockerLogged ("printenv_" + $EnvName) @(
    "exec", $DbContainer, "printenv", $EnvName)
  if ($envResult.ExitCode -ne 0) { return $null }
  $valueLines = Split-OutputLines $envResult.StdOut
  if ($valueLines.Count -ne 1) { return $null }
  $value = $valueLines[0].Trim()
  if ($value.Length -gt 128) { return $null }
  if ($value -notmatch '^[A-Za-z_][A-Za-z0-9_.\-]*$') {
    return $null
  }
  return $value
}
$ContainerUser = Get-ContainerEnvValue "POSTGRES_USER"
if (-not $ContainerUser) {
  Finish "QUERY_FAILED" "container_env_missing_or_unsafe" 2
}
$ContainerDb = Get-ContainerEnvValue "POSTGRES_DB"
if (-not $ContainerDb) {
  Finish "QUERY_FAILED" "container_env_missing_or_unsafe" 2
}
Log-Line "container_env_user_db=present_validated_not_printed"

function Invoke-ReadOnlySql($Sql) {
  $sqlText = [string]$Sql
  if (-not $sqlText.EndsWith("`n")) { $sqlText += "`n" }
  $sqlResult = Invoke-DockerLogged "psql" @(
    "exec", "-i", $DbContainer, "psql", "-v",
    "ON_ERROR_STOP=1", "-At", "-U", $ContainerUser,
    "-d", $ContainerDb) $sqlText
  if ($sqlResult.ExitCode -ne 0) { return $null }
  return ,(Split-OutputLines $sqlResult.StdOut)
}

# SQL kind contract (SelfTest shim classification): the
# three read-only SQL texts carry disjoint unique markers
# in their output literals -- identity: 'IDENTITY|',
# schema discovery: information_schema.tables, counts:
# 'DB_SIZE|' (always the first count query). The count
# SQL also contains current_database() inside
# pg_database_size(...), so current_database alone is
# NEVER a kind marker: a shim classifying on it returns
# the identity row for the count query, actual_alembic
# stays empty and every count-reaching scenario ends in
# VERSION_MISMATCH (owner-PC aebc7b3, 10 failures). The
# shim must match exactly one unique marker per SQL and
# fail closed on zero or multiple markers. Real docker
# ignores this contract; it only pins the SQL texts.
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
     'quant2_news_entity_links','alembic_version',
     'quant2_news_fund_impacts','quant2_news_fetch_runs',
     'quant2_news_events')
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
                         "quant2_news_entity_links",
                         "quant2_news_fund_impacts")) {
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
Log-Line ("REFERENCE allowed_alembic=" +
          ($script:AllowedAlembic -join ",") +
          " funds_unique=30915 nav=0 (reported, compare only)")

# ---- 4. Explicit final status (never unconditional) ----
if ($missingRequired.Count -gt 0) {
  Finish "SCHEMA_MISMATCH" `
    ("missing_required_tables=" + ($missingRequired -join ",")) 2
}
if (-not $script:AlembicContracts.ContainsKey(
      $actualAlembic)) {
  Finish "VERSION_MISMATCH" `
    ("actual_alembic=" + $actualAlembic +
     " allowed_alembic_set=" +
     ($script:AllowedAlembic -join ",") +
     " do_not_migrate_from_this_script") 2
}
if ($ExpectedAlembic -and
    $actualAlembic -ne $ExpectedAlembic) {
  Finish "VERSION_MISMATCH" `
    ("actual_alembic=" + $actualAlembic +
     " expected_alembic=" + $ExpectedAlembic +
     " do_not_migrate_from_this_script") 2
}
Log-Line ("alembic_contract=" + $actualAlembic)
$versionContract = $script:AlembicContracts[$actualAlembic]
# Guard empty/single-element array unrolling: an empty
# Tables list must stay empty, never become one $null
# pipeline item (ContainsKey($null) would throw).
$contractTables = @()
if ($versionContract.Tables) {
  $contractTables = @($versionContract.Tables)
}
$missingContractTables = @($contractTables |
  Where-Object { -not $tableSet.ContainsKey($_) })
if ($missingContractTables.Count -gt 0) {
  Finish "SCHEMA_MISMATCH" `
    ("missing_version_contract_tables=" +
     ($missingContractTables -join ",") +
     " alembic=" + $actualAlembic) 2
}
$missingContractColumns = @()
foreach ($contractTable in $versionContract.Columns.Keys) {
  $contractColumns = @()
  if ($versionContract.Columns[$contractTable]) {
    $contractColumns =
      @($versionContract.Columns[$contractTable])
  }
  foreach ($contractColumn in $contractColumns) {
    if (-not $columnSet.ContainsKey($contractTable) -or
        -not $columnSet[$contractTable].ContainsKey(
          $contractColumn)) {
      $missingContractColumns +=
        ($contractTable + "." + $contractColumn)
    }
  }
}
if ($missingContractColumns.Count -gt 0) {
  Finish "SCHEMA_MISMATCH" `
    ("missing_version_contract_columns=" +
     (($missingContractColumns | Sort-Object) -join ",") +
     " alembic=" + $actualAlembic) 2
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
