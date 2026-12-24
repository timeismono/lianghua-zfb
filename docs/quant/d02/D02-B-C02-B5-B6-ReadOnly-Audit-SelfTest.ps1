# D02-B-C02 B5/B6 read-only audit SelfTest. Windows
# PowerShell 5.1, ASCII only. A docker.cmd shim (backed by a
# generated PowerShell shim) stands in for Docker; the real
# business container is never touched. The shim fails closed
# on any SQL it does not recognise, and every launched
# scenario asserts the shim was actually hit before
# trusting output.
#
# Isolation boundary (fail-closed BEFORE launch):
# Prepending the shim directory to PATH is NOT sufficient
# proof: command resolution walks PATH directories in
# order, but WITHIN one directory PATHEXT order applies
# (typically .COM;.EXE;.BAT;.CMD;...), so a docker.exe in
# the same directory as the docker.cmd shim would win, and
# any earlier PATH directory containing a docker.* would
# win over the shim. Therefore, before EVERY audit child
# launch this SelfTest simulates that resolution against
# the exact PATH/PATHEXT the child will inherit and
# requires the result to be exactly the expected temporary
# shim path with type batch; on any mismatch the audit
# child is NOT started at all. The verified absolute shim
# path and type are then passed explicitly to the audit
# script (-DockerCommandPath / -DockerCommandType), and
# the audit script itself performs no PATH resolution.
# Blocked scenarios prove non-launch via an absent launch
# marker, absent shim call log and absent audit log.
#
# Scenarios (21): the original 13 (clean_no_data_blocked,
# legal_avail_gt_fetched, hard_inconsistency,
# anomaly_candidate, missing_table, missing_column,
# type_mismatch, permission_denied, discovery_failed,
# metric_timeout, partial_metric_failure,
# identity_mismatch, alembic_mismatch) plus
# path_real_exe_after_shim, chinese_space_path,
# shim_not_hit_detected, same_dir_exe_shadows_cmd_blocked,
# unexpected_docker_path_blocked, and the B7 asset-location
# scenarios asset_location_clean,
# asset_location_missing_sync_table and
# asset_location_partial_failure. The default scenarios run
# without -IncludeAssetLocation and must not emit B7 rows.
param(
  [string]$AuditScript = ""
)
$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
if (-not $AuditScript) {
  $AuditScript = Join-Path $PSScriptRoot `
    "D02-B-C02-B5-B6-ReadOnly-Audit.ps1"
}
if (-not (Test-Path -LiteralPath $AuditScript)) {
  Write-Host "SELFTEST_RESULT=FAIL reason=audit_script_not_found"
  exit 1
}
$auditText = [System.IO.File]::ReadAllText($AuditScript)

# ---- static checks ----
$script:StaticTotal = 0
$script:StaticFailed = 0
function Static-Check($Name, $Ok) {
  $script:StaticTotal += 1
  if (-not $Ok) {
    $script:StaticFailed += 1
    Write-Host ("static_failed=" + $Name)
  }
}
Static-Check "no_global_pass_token" `
  (-not $auditText.Contains("PASS"))
Static-Check "summary_partial" `
  ($auditText.Contains("B5B6_AUDIT_SUMMARY=PARTIAL"))
Static-Check "b6_blocked" ($auditText.Contains("B6-02|BLOCKED"))
Static-Check "no_data_state" ($auditText.Contains("NO_DATA"))
Static-Check "no_password_env" `
  (-not $auditText.Contains("POSTGRES_PASSWORD"))
Static-Check "guid_log" ($auditText.Contains("NewGuid"))
Static-Check "identity_labels" `
  ($auditText.Contains("com.docker.compose.project.working_dir"))
Static-Check "discovery_privilege" `
  ($auditText.Contains("has_table_privilege"))
$metricBlocks = [regex]::Matches($auditText,
  '\$script:MetricSql\["B[57]-\d\d"\]')
Static-Check "fourteen_metric_sql_blocks" `
  ($metricBlocks.Count -eq 14)
$readonlyBlocks = [regex]::Matches($auditText,
  "BEGIN TRANSACTION READ ONLY;")
# identity + alembic + discovery + 14 metrics = 17
Static-Check "all_sql_readonly" ($readonlyBlocks.Count -eq 17)
$timeoutBlocks = [regex]::Matches($auditText,
  "statement_timeout = '30s'")
Static-Check "all_sql_timeout" ($timeoutBlocks.Count -eq 17)
Static-Check "asset_location_switch" `
  ($auditText.Contains("IncludeAssetLocation"))
Static-Check "b7_summary_token" `
  ($auditText.Contains("B7_ASSET_LOCATION_SUMMARY="))
Static-Check "b7_code_set_md5" `
  ($auditText.Contains("code_set_md5="))
Static-Check "b7_expected_inventory" `
  ($auditText.Contains("anomaly_unexpected_table="))
foreach ($banned in @("INSERT INTO", "UPDATE ", "DELETE FROM",
                      "DROP TABLE", "ALTER TABLE",
                      "CREATE TABLE", "TRUNCATE", "compose up",
                      "docker start", "docker stop")) {
  Static-Check ("banned_absent_" + $banned) `
    (-not $auditText.Contains($banned))
}
# Explicit docker path contract: the audit script must
# never resolve docker from PATH/PATHEXT itself.
Static-Check "audit_no_path_resolution" `
  (-not $auditText.Contains("Get-Command"))
Static-Check "audit_explicit_path_param" `
  ($auditText.Contains("DockerCommandPath"))
Static-Check "audit_explicit_type_param" `
  ($auditText.Contains("DockerCommandType"))
Static-Check "audit_drive_absolute_only" `
  ($auditText.Contains("docker_command_path_not_absolute"))
Static-Check "audit_name_must_be_docker" `
  ($auditText.Contains("docker_command_name_must_be_docker"))
Static-Check "audit_type_mismatch_token" `
  ($auditText.Contains("docker_command_type_mismatch_extension"))
Static-Check "audit_changed_since_validation" `
  ($auditText.Contains("docker_command_changed_since_validation"))
Static-Check "audit_assumed_anomaly_not_hard" `
  ($auditText.Contains("anomaly_assumed_basis_null"))

# ---- shim generation ----
$root = Join-Path $env:TEMP ("b5b6-selftest-" +
  [System.Guid]::NewGuid().ToString("N"))
$shimDir = Join-Path $root "shim"
$projDir = Join-Path $root "project"
$logBase = Join-Path $root "localappdata"
New-Item -ItemType Directory -Force -Path $shimDir | Out-Null
New-Item -ItemType Directory -Force -Path $projDir | Out-Null
New-Item -ItemType Directory -Force -Path $logBase | Out-Null

$shimPs1 = @'
$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$scenario = $env:B5B6_SHIM_SCENARIO
$callLog = $env:B5B6_SHIM_LOG
$workDir = $env:B5B6_SHIM_WORKDIR
$argv = @($args)
if ($callLog) {
  [System.IO.File]::AppendAllText($callLog,
    (($argv -join " ") + "`r`n"),
    (New-Object System.Text.UTF8Encoding($false)))
}
if ($argv.Count -ge 1 -and $argv[0] -eq "ps") {
  Write-Output "cid0001"
  exit 0
}
if ($argv.Count -ge 1 -and $argv[0] -eq "inspect") {
  $labelDir = $workDir
  if ($scenario -eq "identity_mismatch") {
    $labelDir = $workDir + "-other"
  }
  $obj = [pscustomobject]@{
    Id = "cid0001"; Name = "/lianghua-s023-db-1"
    State = [pscustomobject]@{ Running = $true }
    Config = [pscustomobject]@{
      Image = "postgres:16"
      Labels = [pscustomobject]@{
        "com.docker.compose.project" = "lianghua-s023"
        "com.docker.compose.service" = "db"
        "com.docker.compose.project.working_dir" = $labelDir } } }
  Write-Output ($obj | ConvertTo-Json -Depth 6 -Compress)
  exit 0
}
if ($argv.Count -ge 4 -and $argv[0] -eq "exec" -and
    $argv[2] -eq "printenv") {
  if ($argv[3] -eq "POSTGRES_USER") { Write-Output "pfm"; exit 0 }
  if ($argv[3] -eq "POSTGRES_DB") {
    Write-Output "private_fund_manager"; exit 0
  }
  exit 9
}
if ($argv.Count -ge 3 -and $argv[0] -eq "exec" -and
    $argv[1] -eq "-i") {
  $sql = [Console]::In.ReadToEnd()
  if ($sql.Contains("IDENTITY|")) {
    Write-Output "IDENTITY|private_fund_manager|pfm|2026-12-24 16:30:00+00"
    exit 0
  }
  if ($sql.Contains("ALEMBIC|")) {
    if ($scenario -eq "alembic_mismatch") {
      Write-Output "ALEMBIC|0009_quant2_s023"
    } else {
      Write-Output "ALEMBIC|0011_quant2_s023e"
    }
    exit 0
  }
  if ($sql.Contains("DISCOVERY_TABLE|")) {
    if ($scenario -eq "discovery_failed") {
      [Console]::Error.WriteLine("shim_discovery_failure")
      exit 1
    }
    $contract = [ordered]@{
      "alembic_version" = "version_num:character varying"
      "quant2_fund_nav" = "fund_code:character varying;nav_date:date;source:character varying;event_time:timestamp with time zone;available_at:timestamp with time zone;available_at_basis:character varying;fetched_at:timestamp with time zone"
      "quant2_etf_daily" = "etf_code:character varying;trade_date:date;source:character varying;event_time:timestamp with time zone;available_at:timestamp with time zone;fetched_at:timestamp with time zone"
      "quant2_index_daily" = "index_code:character varying;trade_date:date;source:character varying;event_time:timestamp with time zone;available_at:timestamp with time zone;fetched_at:timestamp with time zone"
      "quant2_stock_daily" = "symbol:character varying;adjust:character varying;trade_date:date;source:character varying;event_time:timestamp with time zone;available_at:timestamp with time zone;fetched_at:timestamp with time zone"
      "quant2_fund_holdings" = "fund_code:character varying;report_period:character varying;disclosed_on:date;asset_type:character varying;security_id:character varying;source:character varying;market:character varying;fetched_at:timestamp with time zone"
      "quant2_news_items" = "id:character varying;source_id:character varying;published_at:timestamp with time zone;published_at_basis:character varying;fetched_at:timestamp with time zone;available_at:timestamp with time zone;available_at_basis:character varying;ingestion_mode:character varying;duplicate_of:character varying;created_at:timestamp with time zone"
      "quant2_news_entity_links" = "id:character varying;news_id:character varying;entity_type:character varying;entity_id:character varying;relation_type:character varying;data_as_of:date;evidence:text;confidence:numeric;exposure_weight:numeric;valid_from:timestamp with time zone;valid_to:timestamp with time zone;available_at:timestamp with time zone;available_at_basis:character varying;created_at:timestamp with time zone"
      "quant2_news_fund_impacts" = "id:character varying;news_id:character varying;fund_code:character varying;security_id:character varying;signal_eligible:boolean;signal_created_at:timestamp with time zone;available_at:timestamp with time zone;available_at_basis:character varying;execution_date:date;confirm_date:date;calendar_basis:character varying;model_version:character varying;created_at:timestamp with time zone"
      "quant2_funds" = "code:character varying;name:character varying;fund_type:character varying;company:character varying;status:character varying;share_class:character varying;source:character varying;fetched_at:timestamp with time zone;quality_status:character varying"
      "quant2_etfs" = "code:character varying;name:character varying;source:character varying;fetched_at:timestamp with time zone;quality_status:character varying"
      "quant2_indices" = "code:character varying;name:character varying;source:character varying;fetched_at:timestamp with time zone;quality_status:character varying"
      "quant2_data_sources" = "name:character varying;enabled:boolean;configured:boolean;status:character varying;last_checked_at:timestamp with time zone;last_error:text"
      "quant2_sync_runs" = "job_type:character varying;provider:character varying;status:character varying;params:json;cursor:character varying;fetched:integer;inserted:integer;updated:integer;skipped:integer;invalid:integer;error:text;started_at:timestamp with time zone;finished_at:timestamp with time zone"
      "quant2_news_sources" = "source_id:character varying;provider_id:character varying;kind:character varying;enabled:boolean;status:character varying;last_success_at:timestamp with time zone;last_failure_at:timestamp with time zone;last_error:text"
      "quant2_news_fetch_runs" = "source_id:character varying;status:character varying;params:json;fetched:integer;retry_count:integer;inserted:integer;duplicates:integer;invalid:integer;failure_reason:text;error:text;started_at:timestamp with time zone;finished_at:timestamp with time zone"
    }
    foreach ($t in $contract.Keys) {
      # Simulate the real discovery scope: only tables named
      # in the audit discovery SQL are returned. In default
      # mode the B7 tables are therefore absent, exactly as
      # on the business DB.
      if (-not $sql.Contains("'" + $t + "'")) { continue }
      if ($scenario -eq "missing_table" -and
          $t -eq "quant2_fund_nav") { continue }
      if ($scenario -eq "asset_location_missing_sync_table" -and
          $t -eq "quant2_sync_runs") { continue }
      $priv = "true"
      if ($scenario -eq "permission_denied" -and
          $t -eq "quant2_fund_holdings") { $priv = "false" }
      Write-Output ("DISCOVERY_TABLE|" + $t + "|" + $priv)
      if ($priv -eq "false") { continue }
      $colSpecs = @($contract[$t] -split ";")
      foreach ($spec in $colSpecs) {
        $pair = @($spec -split ":", 2)
        if ($scenario -eq "missing_column" -and
            $t -eq "quant2_news_items" -and
            $pair[0] -eq "ingestion_mode") { continue }
        $type = $pair[1]
        if ($scenario -eq "type_mismatch" -and
            $t -eq "quant2_fund_nav" -and
            $pair[0] -eq "available_at") {
          $type = "timestamp without time zone"
        }
        Write-Output ("DISCOVERY_COLUMN|" + $t + "|" +
          $pair[0] + "|" + $type)
      }
    }
    exit 0
  }
  foreach ($mid in @("B5-01","B5-02","B5-03","B5-04",
                     "B5-05","B5-06","B5-07","B5-08",
                     "B7-01","B7-02","B7-03","B7-04",
                     "B7-05","B7-06")) {
    if ($sql.Contains("METRIC|" + $mid + "|")) {
      if ($scenario -eq "metric_timeout" -and $mid -eq "B5-03") {
        Start-Sleep -Seconds 6
      }
      if ($scenario -eq "partial_metric_failure" -and
          $mid -eq "B5-04") {
        [Console]::Error.WriteLine("shim_metric_failure")
        exit 1
      }
      if ($scenario -eq "asset_location_partial_failure" -and
          $mid -eq "B7-04") {
        [Console]::Error.WriteLine("shim_b7_metric_failure")
        exit 1
      }
      $total = 10
      if ($mid -eq "B5-01" -or $mid -eq "B5-08") { $total = 0 }
      $extra = ""
      if ($scenario -eq "legal_avail_gt_fetched" -and
          $mid -eq "B5-07") {
        $extra = "|dist_holding_avail_gt_item_fetched=3"
      }
      if ($scenario -eq "legal_avail_gt_fetched" -and
          $mid -eq "B5-08") {
        $total = 2
        $extra = "|dist_avail_gt_item_fetched=2"
      }
      if ($scenario -eq "hard_inconsistency" -and
          $mid -eq "B5-06") {
        $extra = "|hard_d_basis_nonnull=2"
      }
      if ($scenario -eq "anomaly_candidate" -and
          $mid -eq "B5-06") {
        $extra = "|anomaly_first_basis_avail_ne_fetched=1"
      }
      Write-Output ("METRIC|" + $mid + "|total=" + $total +
        "|hard_zero=0|anomaly_zero=0" + $extra)
      exit 0
    }
  }
  [Console]::Error.WriteLine("shim_unknown_sql")
  exit 9
}
[Console]::Error.WriteLine("shim_unknown_argv")
exit 9
'@
$shimPs1Path = Join-Path $shimDir "docker-shim.ps1"
[System.IO.File]::WriteAllText($shimPs1Path, $shimPs1,
  (New-Object System.Text.UTF8Encoding($false)))
$shimCmd = "@echo off`r`n" +
  "powershell -NoProfile -ExecutionPolicy Bypass -File " +
  "`"%~dp0docker-shim.ps1`" %*`r`n"
[System.IO.File]::WriteAllText(
  (Join-Path $shimDir "docker.cmd"), $shimCmd,
  (New-Object System.Text.ASCIIEncoding))

# scenario -> expected exit, required substrings, banned
$scenarios = [ordered]@{
  "clean_no_data_blocked" = @{
    Exit = 0; Timeout = 30
    Need = @("METRIC_STATUS|B5-01|NO_DATA",
             "METRIC_STATUS|B5-08|NO_DATA",
             "METRIC_STATUS|B6-02|BLOCKED",
             "asset_location_included=false",
             "B5B6_AUDIT_SUMMARY=PARTIAL")
    Ban = @("CONTRACT_INCONSISTENCY_FOUND",
            "METRIC_STATUS|B7-",
            "B7_ASSET_LOCATION_SUMMARY=") }
  "legal_avail_gt_fetched" = @{
    Exit = 0; Timeout = 30
    Need = @("METRIC_STATUS|B5-07|OBSERVED",
             "dist_holding_avail_gt_item_fetched=3")
    Ban = @("ANOMALY_CANDIDATES") }
  "hard_inconsistency" = @{
    Exit = 2; Timeout = 30
    Need = @("METRIC_STATUS|B5-06|CONTRACT_INCONSISTENCY_FOUND",
             "B5B6_AUDIT_SUMMARY=PARTIAL")
    Ban = @() }
  "anomaly_candidate" = @{
    Exit = 2; Timeout = 30
    Need = @("METRIC_STATUS|B5-06|ANOMALY_CANDIDATES")
    Ban = @("CONTRACT_INCONSISTENCY_FOUND") }
  "missing_table" = @{
    Exit = 2; Timeout = 30
    Need = @("TABLE_VERDICT|quant2_fund_nav|SCHEMA_MISSING",
             "METRIC_STATUS|B5-01|SCHEMA_MISSING",
             "METRIC_STATUS|B5-06|OBSERVED")
    Ban = @() }
  "missing_column" = @{
    Exit = 2; Timeout = 30
    Need = @("missing_column:ingestion_mode",
             "METRIC_STATUS|B5-06|SCHEMA_MISSING",
             "METRIC_STATUS|B5-07|SCHEMA_MISSING",
             "METRIC_STATUS|B5-05|OBSERVED")
    Ban = @() }
  "type_mismatch" = @{
    Exit = 2; Timeout = 30
    Need = @("type_mismatch:available_at",
             "METRIC_STATUS|B5-01|SCHEMA_MISSING")
    Ban = @() }
  "permission_denied" = @{
    Exit = 2; Timeout = 30
    Need = @("TABLE_VERDICT|quant2_fund_holdings|PERMISSION_DENIED",
             "METRIC_STATUS|B5-05|PERMISSION_DENIED",
             "METRIC_STATUS|B5-06|OBSERVED")
    Ban = @() }
  "discovery_failed" = @{
    Exit = 2; Timeout = 30
    Need = @("B5B6_AUDIT_STATUS=DISCOVERY_FAILED",
             "metrics=NOT_RUN")
    Ban = @("METRIC_STATUS|B5-01|OBSERVED") }
  "metric_timeout" = @{
    Exit = 2; Timeout = 2
    Need = @("METRIC_STATUS|B5-03|QUERY_TIMEOUT",
             "METRIC_STATUS|B5-06|OBSERVED",
             "B5B6_AUDIT_SUMMARY=PARTIAL")
    Ban = @() }
  "partial_metric_failure" = @{
    Exit = 2; Timeout = 30
    Need = @("METRIC_STATUS|B5-04|QUERY_FAILED",
             "METRIC_STATUS|B5-05|OBSERVED",
             "METRIC_STATUS|B5-08|NO_DATA")
    Ban = @() }
  "identity_mismatch" = @{
    Exit = 2; Timeout = 30
    Need = @("B5B6_AUDIT_STATUS=IDENTITY_MISMATCH",
             "metrics=NOT_RUN")
    Ban = @("METRIC|B5-01|") }
  "alembic_mismatch" = @{
    Exit = 2; Timeout = 30
    Need = @("B5B6_AUDIT_STATUS=VERSION_MISMATCH",
             "metrics=NOT_RUN")
    Ban = @("METRIC|B5-01|") }
}

# ---- preflight: simulate PATH/PATHEXT docker resolution ----
# Resolution model (PowerShell 5.1 Get-Command -CommandType
# Application and cmd.exe agree on this core): PATH
# directories are walked in order; within one directory the
# PATHEXT extensions are tried in order, so docker.exe
# beats docker.cmd in the SAME directory, while a
# docker.cmd in an EARLIER directory beats a docker.exe in
# a later one. PowerShell does not search the current
# directory for bare names; cmd.exe does, which is one
# more reason the audit script never uses a bare name.
# An empty PATH entry is treated as the current directory
# here (conservative, cmd-compatible).
function Normalize-FullPath($PathText) {
  try {
    $full = [System.IO.Path]::GetFullPath([string]$PathText)
  } catch {
    return [string]$PathText
  }
  return $full.TrimEnd("\", "/")
}
function Get-DockerTypeFromExtension($Ext) {
  if ($Ext -eq ".exe" -or $Ext -eq ".com") { return "exe" }
  if ($Ext -eq ".cmd" -or $Ext -eq ".bat") { return "batch" }
  return "other"
}
function Resolve-DockerFromPathEnv {
  param(
    [string]$PathValue,
    [string]$PathExtValue
  )
  $exts = @()
  foreach ($e in @($PathExtValue -split ";")) {
    $t = $e.Trim().ToLowerInvariant()
    if ($t) {
      if (-not $t.StartsWith(".")) { $t = "." + $t }
      $exts += $t
    }
  }
  foreach ($dirRaw in @($PathValue -split ";")) {
    $dir = $dirRaw.Trim().Trim('"')
    if (-not $dir) { $dir = (Get-Location).Path }
    $dir = [System.Environment]::ExpandEnvironmentVariables($dir)
    foreach ($ext in $exts) {
      $candidate = Join-Path $dir ("docker" + $ext)
      if (Test-Path -LiteralPath $candidate -PathType Leaf) {
        return [pscustomobject]@{
          Path = (Normalize-FullPath $candidate)
          Type = (Get-DockerTypeFromExtension $ext)
          Name = ("docker" + $ext) }
      }
    }
  }
  return $null
}
function Test-DockerPreflight {
  # Fail-closed gate run BEFORE every audit child launch.
  param(
    [string]$ExpectedPath,
    [string]$ExpectedType,
    [string]$PathValue,
    [string]$PathExtValue
  )
  $expectedFull = Normalize-FullPath $ExpectedPath
  $resolved = Resolve-DockerFromPathEnv `
    -PathValue $PathValue -PathExtValue $PathExtValue
  if ($null -eq $resolved) {
    return [pscustomobject]@{
      Ok = $false; Reason = "docker_not_resolved_from_path"
      ResolvedPath = ""; ResolvedType = ""; ResolvedName = "" }
  }
  $ok = ($resolved.Path -ieq $expectedFull) -and
    ($resolved.Type -eq $ExpectedType) -and
    (Test-Path -LiteralPath $expectedFull -PathType Leaf)
  $reason = "resolved_matches_expected_shim"
  if (-not $ok) {
    $reason = "resolved_docker_is_not_expected_shim"
  }
  return [pscustomobject]@{
    Ok = $ok; Reason = $reason
    ResolvedPath = $resolved.Path
    ResolvedType = $resolved.Type
    ResolvedName = $resolved.Name }
}
function Get-AuditLogCount($BaseDir) {
  if (-not (Test-Path -LiteralPath $BaseDir)) { return 0 }
  $found = @(Get-ChildItem -LiteralPath $BaseDir -Recurse `
    -Filter "b5b6-readonly-audit-*.log" `
    -ErrorAction SilentlyContinue)
  return $found.Count
}
function Invoke-AuditChild {
  # The ONLY place an audit child process is started. The
  # launch marker is written first so blocked scenarios can
  # prove this function was never reached. The verified
  # absolute shim path/type are passed explicitly; the
  # audit script performs no PATH resolution of its own.
  param(
    [string]$AuditPath,
    [string]$ProjectPath,
    [int]$TimeoutSec,
    [string]$ExpectedShimPath,
    [string]$LaunchMarker,
    [bool]$IncludeAssetLocation = $false
  )
  [System.IO.File]::WriteAllText($LaunchMarker,
    "audit_launch_attempted`r`n",
    (New-Object System.Text.UTF8Encoding($false)))
  $ErrorActionPreference = "Continue"
  if ($IncludeAssetLocation) {
    $output = & powershell -NoProfile -ExecutionPolicy Bypass `
      -File $AuditPath -ProjectDir $ProjectPath `
      -DockerTimeoutSec $TimeoutSec `
      -DockerCommandPath $ExpectedShimPath `
      -DockerCommandType "batch" -IncludeAssetLocation `
      2>&1 | Out-String
  } else {
    $output = & powershell -NoProfile -ExecutionPolicy Bypass `
      -File $AuditPath -ProjectDir $ProjectPath `
      -DockerTimeoutSec $TimeoutSec `
      -DockerCommandPath $ExpectedShimPath `
      -DockerCommandType "batch" 2>&1 | Out-String
  }
  $code = $LASTEXITCODE
  $ErrorActionPreference = "Stop"
  return [pscustomobject]@{ Output = $output; ExitCode = $code }
}

# ---- extra isolation fixtures ----
$expectedShimPath = Join-Path $shimDir "docker.cmd"
# A dummy docker.exe that must never execute (not a real
# binary; if anything ran it, the scenario would fail).
$realExeDir = Join-Path $root "real-exe"
New-Item -ItemType Directory -Force -Path $realExeDir | Out-Null
[System.IO.File]::WriteAllText(
  (Join-Path $realExeDir "docker.exe"),
  "dummy-not-a-real-executable-must-never-run",
  (New-Object System.Text.ASCIIEncoding))
# Same directory holding BOTH docker.exe and docker.cmd:
# PATHEXT order makes the .exe win resolution there.
$bothDir = Join-Path $root "both-exe-and-cmd"
New-Item -ItemType Directory -Force -Path $bothDir | Out-Null
Copy-Item -LiteralPath (Join-Path $shimDir "docker.cmd") `
  -Destination (Join-Path $bothDir "docker.cmd")
Copy-Item -LiteralPath $shimPs1Path `
  -Destination (Join-Path $bothDir "docker-shim.ps1")
[System.IO.File]::WriteAllText(
  (Join-Path $bothDir "docker.exe"),
  "dummy-not-a-real-executable-must-never-run",
  (New-Object System.Text.ASCIIEncoding))
# A different, unexpected docker.cmd earlier on PATH.
$otherDir = Join-Path $root "unexpected-shim"
New-Item -ItemType Directory -Force -Path $otherDir | Out-Null
Copy-Item -LiteralPath (Join-Path $shimDir "docker.cmd") `
  -Destination (Join-Path $otherDir "docker.cmd")
Copy-Item -LiteralPath $shimPs1Path `
  -Destination (Join-Path $otherDir "docker-shim.ps1")
# A silent docker.cmd that never logs a call: used to
# prove shim_not_hit detection actually fires.
$silentDir = Join-Path $root "silent-shim"
New-Item -ItemType Directory -Force -Path $silentDir | Out-Null
[System.IO.File]::WriteAllText(
  (Join-Path $silentDir "docker.cmd"),
  "@echo off`r`nexit /b 9`r`n",
  (New-Object System.Text.ASCIIEncoding))
# Chinese + space paths. This file stays ASCII-only (PS5.1
# decodes BOM-less scripts as ANSI), so the characters are
# built from code points: U+4E2D U+6587 = zhong wen,
# U+7A7A U+683C = kong ge.
$zhWen = [string][char]0x4E2D + [char]0x6587
$zhKongGe = [string][char]0x7A7A + [char]0x683C
$zhName = $zhWen + " " + $zhKongGe
$zhRoot = Join-Path $root $zhName
$zhShimDir = Join-Path $zhRoot $zhName
$zhProjDir = Join-Path $zhRoot ("project " + $zhName)
New-Item -ItemType Directory -Force -Path $zhShimDir | Out-Null
New-Item -ItemType Directory -Force -Path $zhProjDir | Out-Null
Copy-Item -LiteralPath (Join-Path $shimDir "docker.cmd") `
  -Destination (Join-Path $zhShimDir "docker.cmd")
Copy-Item -LiteralPath $shimPs1Path `
  -Destination (Join-Path $zhShimDir "docker-shim.ps1")
$zhAuditPath = Join-Path $zhRoot ($zhName + "-audit.ps1")
Copy-Item -LiteralPath $AuditScript -Destination $zhAuditPath
$zhShimPath = Join-Path $zhShimDir "docker.cmd"

$cleanNeed = @("METRIC_STATUS|B5-01|NO_DATA",
               "METRIC_STATUS|B5-08|NO_DATA",
               "METRIC_STATUS|B6-02|BLOCKED",
               "B5B6_AUDIT_SUMMARY=PARTIAL")
$cleanBan = @("CONTRACT_INCONSISTENCY_FOUND",
              "METRIC_STATUS|B7-",
              "B7_ASSET_LOCATION_SUMMARY=")

# Unified run list: original 13 launch scenarios with
# unchanged assertions, plus the isolation scenarios.
$runSpecs = @()
foreach ($name in $scenarios.Keys) {
  $spec = $scenarios[$name]
  $runSpecs += @{
    Name = $name; Mode = "launch"; ShimScenario = $name
    Exit = $spec.Exit; Timeout = $spec.Timeout
    AssetLocation = $false
    Need = @($spec.Need); Ban = @($spec.Ban) }
}
$runSpecs += @{
  Name = "path_real_exe_after_shim"; Mode = "launch_real_exe_after"
  ShimScenario = "clean_no_data_blocked"
  Exit = 0; Timeout = 30; Need = $cleanNeed; Ban = $cleanBan }
$runSpecs += @{
  Name = "chinese_space_path"; Mode = "launch_chinese"
  ShimScenario = "clean_no_data_blocked"
  Exit = 0; Timeout = 30
  Need = $cleanNeed + @("docker_command_name=docker.cmd")
  Ban = $cleanBan }
$runSpecs += @{
  Name = "shim_not_hit_detected"; Mode = "meta_shim_not_hit"
  ShimScenario = "clean_no_data_blocked"
  Exit = 2; Timeout = 30; Need = @(); Ban = @() }
$runSpecs += @{
  Name = "same_dir_exe_shadows_cmd_blocked"
  Mode = "blocked_same_dir_exe"
  ShimScenario = "clean_no_data_blocked"
  Exit = 0; Timeout = 30; Need = @(); Ban = @() }
$runSpecs += @{
  Name = "unexpected_docker_path_blocked"
  Mode = "blocked_unexpected"
  ShimScenario = "clean_no_data_blocked"
  Exit = 0; Timeout = 30; Need = @(); Ban = @() }
$runSpecs += @{
  Name = "asset_location_clean"; Mode = "launch"
  ShimScenario = "asset_location_clean"
  Exit = 0; Timeout = 30; AssetLocation = $true
  Need = @("asset_location_included=true",
           "METRIC_STATUS|B7-01|OBSERVED",
           "METRIC_STATUS|B7-06|OBSERVED",
           "B7_ASSET_LOCATION_SUMMARY=OBSERVED",
           "B5B6_AUDIT_SUMMARY=PARTIAL")
  Ban = @("CONTRACT_INCONSISTENCY_FOUND") }
$runSpecs += @{
  Name = "asset_location_missing_sync_table"; Mode = "launch"
  ShimScenario = "asset_location_missing_sync_table"
  Exit = 2; Timeout = 30; AssetLocation = $true
  Need = @("TABLE_VERDICT|quant2_sync_runs|SCHEMA_MISSING",
           "METRIC_STATUS|B7-01|SCHEMA_MISSING",
           "METRIC_STATUS|B7-02|OBSERVED",
           "B7_ASSET_LOCATION_SUMMARY=PARTIAL")
  Ban = @() }
$runSpecs += @{
  Name = "asset_location_partial_failure"; Mode = "launch"
  ShimScenario = "asset_location_partial_failure"
  Exit = 2; Timeout = 30; AssetLocation = $true
  Need = @("METRIC_STATUS|B7-04|QUERY_FAILED",
           "METRIC_STATUS|B7-05|OBSERVED",
           "B7_ASSET_LOCATION_SUMMARY=PARTIAL")
  Ban = @() }

$oldPath = $env:PATH
$oldLocalAppData = $env:LOCALAPPDATA
$oldPathExt = $env:PATHEXT
$pathExtValue = $env:PATHEXT
if (-not $pathExtValue) {
  $pathExtValue = ".COM;.EXE;.BAT;.CMD;.VBS;.VBE;.JS;.JSE;.WSF;.WSH;.MSC"
}
$passed = 0; $failed = 0
foreach ($run in $runSpecs) {
  $name = $run.Name
  $mode = $run.Mode
  # Per-mode fixture selection.
  $expectedPath = $expectedShimPath
  $pathPrefix = @($shimDir)
  $projPath = $projDir
  $auditPath = $AuditScript
  if ($mode -eq "launch_real_exe_after") {
    # Real docker.exe later on PATH: directory order means
    # the earlier shim directory must still win resolution.
    $pathPrefix = @($shimDir, $realExeDir)
  }
  if ($mode -eq "launch_chinese") {
    $expectedPath = $zhShimPath
    $pathPrefix = @($zhShimDir)
    $projPath = $zhProjDir
    $auditPath = $zhAuditPath
  }
  if ($mode -eq "meta_shim_not_hit") {
    $expectedPath = Join-Path $silentDir "docker.cmd"
    $pathPrefix = @($silentDir)
  }
  if ($mode -eq "blocked_same_dir_exe") {
    $expectedPath = Join-Path $bothDir "docker.cmd"
    $pathPrefix = @($bothDir)
  }
  if ($mode -eq "blocked_unexpected") {
    $expectedPath = $expectedShimPath
    $pathPrefix = @($otherDir, $shimDir)
  }
  $callLog = Join-Path $root ("calls-" + $name + ".log")
  $launchMarker = Join-Path $root ("launch-" + $name + ".marker")
  $logBaseScenario = Join-Path $root ("localappdata-" + $name)
  New-Item -ItemType Directory -Force `
    -Path $logBaseScenario | Out-Null
  $childPath = (($pathPrefix -join ";") + ";" + $oldPath)
  $env:B5B6_SHIM_SCENARIO = $run.ShimScenario
  $env:B5B6_SHIM_LOG = $callLog
  $env:B5B6_SHIM_WORKDIR = $projPath
  $env:PATH = $childPath
  $env:PATHEXT = $pathExtValue
  $env:LOCALAPPDATA = $logBaseScenario

  # Fail-closed preflight BEFORE any audit child starts,
  # against the exact PATH/PATHEXT the child would inherit.
  $preflight = Test-DockerPreflight `
    -ExpectedPath $expectedPath -ExpectedType "batch" `
    -PathValue $childPath -PathExtValue $pathExtValue
  $problems = @()
  $output = ""
  $code = 0
  if ($mode -like "blocked_*") {
    # Expected outcome: preflight mismatch and NO launch.
    if ($preflight.Ok) {
      $problems += "preflight_unexpectedly_ok"
    }
    if ($mode -eq "blocked_same_dir_exe" -and
        $preflight.ResolvedName -ne "docker.exe") {
      $problems += ("resolved_name=" + $preflight.ResolvedName +
        "_expected=docker.exe")
    }
    if ($mode -eq "blocked_unexpected" -and
        ($preflight.ResolvedPath -ieq
          (Normalize-FullPath $expectedPath))) {
      $problems += "resolved_path_unexpectedly_expected_shim"
    }
    if (Test-Path -LiteralPath $launchMarker) {
      $problems += "audit_child_was_started"
    }
    if (Test-Path -LiteralPath $callLog) {
      $problems += "shim_call_log_present"
    }
    if ((Get-AuditLogCount $logBaseScenario) -ne 0) {
      $problems += "audit_log_created"
    }
    if ($problems.Count -eq 0) {
      Write-Host ("preflight=blocked reason=" +
        $preflight.Reason + " resolved_name=" +
        $preflight.ResolvedName +
        " resolved_type=" + $preflight.ResolvedType +
        " audit_not_started=true")
    }
  } elseif (-not $preflight.Ok) {
    # Launch was expected but resolution is not the shim:
    # fail closed, do not start the audit child.
    $problems += ("preflight_blocked reason=" +
      $preflight.Reason + " resolved_name=" +
      $preflight.ResolvedName)
    if (Test-Path -LiteralPath $launchMarker) {
      $problems += "audit_child_was_started"
    }
  } else {
    Write-Host ("preflight=ok resolved_name=" +
      $preflight.ResolvedName + " resolved_type=" +
      $preflight.ResolvedType +
      " explicit_path_passed=true")
    $child = Invoke-AuditChild -AuditPath $auditPath `
      -ProjectPath $projPath -TimeoutSec $run.Timeout `
      -ExpectedShimPath $expectedPath `
      -LaunchMarker $launchMarker `
      -IncludeAssetLocation ([bool]$run.AssetLocation)
    $output = $child.Output
    $code = $child.ExitCode
    if ($mode -eq "meta_shim_not_hit") {
      # Meta-scenario: passes only if the shim_not_hit
      # detection condition truly holds (no call log) and
      # the audit failed instead of trusting empty output.
      if (Test-Path -LiteralPath $callLog) {
        $problems += "shim_call_log_unexpectedly_present"
      }
      if ($code -eq 0) {
        $problems += "audit_exit_0_without_shim_hit"
      }
      if ($problems.Count -eq 0) {
        Write-Host ("shim_not_hit_detection=triggered" +
          " audit_exit=" + $code)
      }
    } else {
      if (-not (Test-Path -LiteralPath $callLog)) {
        $problems += "shim_not_hit"
      } else {
        $calls = [System.IO.File]::ReadAllText($callLog)
        if (-not $calls.Contains("ps -aq")) {
          $problems += "shim_first_call_not_ps"
        }
      }
      if ($code -ne $run.Exit) {
        $problems += ("exit=" + $code +
          "_expected=" + $run.Exit)
      }
      foreach ($need in @($run.Need)) {
        if (-not $output.Contains($need)) {
          $problems += ("missing:" + $need)
        }
      }
      foreach ($ban in @($run.Ban)) {
        if ($output.Contains($ban)) {
          $problems += ("banned_present:" + $ban)
        }
      }
      if ($output.Contains("PASS")) {
        $problems += "global_pass_token_present"
      }
    }
  }
  if ($problems.Count -eq 0) {
    $passed += 1
    Write-Host ("scenario=" + $name + " result=ok exit=" + $code)
  } else {
    $failed += 1
    Write-Host ("scenario=" + $name + " result=FAIL " +
      ($problems -join ","))
    if ($output) { Write-Host $output }
  }
}
$env:PATH = $oldPath
$env:LOCALAPPDATA = $oldLocalAppData
if ($null -eq $oldPathExt) {
  Remove-Item Env:PATHEXT -ErrorAction SilentlyContinue
} else {
  $env:PATHEXT = $oldPathExt
}
Remove-Item Env:B5B6_SHIM_SCENARIO -ErrorAction SilentlyContinue
Remove-Item Env:B5B6_SHIM_LOG -ErrorAction SilentlyContinue
Remove-Item Env:B5B6_SHIM_WORKDIR -ErrorAction SilentlyContinue
$total = $passed + $failed
if ($failed -eq 0 -and $script:StaticFailed -eq 0) {
  Write-Host ("SELFTEST_RESULT=PASS scenarios=" + $total +
    " passed=" + $passed + " failed=0 static_checks=" +
    $script:StaticTotal + " static_failed=0")
  exit 0
}
Write-Host ("SELFTEST_RESULT=FAIL scenarios=" + $total +
  " passed=" + $passed + " failed=" + $failed +
  " static_checks=" + $script:StaticTotal +
  " static_failed=" + $script:StaticFailed)
exit 1
