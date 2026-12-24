# D02-B-C02 B5/B6 read-only audit SelfTest. Windows
# PowerShell 5.1, ASCII only. A docker.cmd shim (backed by a
# generated PowerShell shim) stands in for Docker; the real
# business container is never touched. The shim fails closed
# on any SQL it does not recognise, and every scenario
# asserts the shim was actually hit before trusting output.
#
# Scenarios: clean_no_data_blocked, legal_avail_gt_fetched,
# hard_inconsistency, anomaly_candidate, missing_table,
# missing_column, type_mismatch, permission_denied,
# discovery_failed, metric_timeout, partial_metric_failure,
# identity_mismatch, alembic_mismatch.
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
  '\$script:MetricSql\["B5-\d\d"\]')
Static-Check "eight_metric_sql_blocks" ($metricBlocks.Count -eq 8)
$readonlyBlocks = [regex]::Matches($auditText,
  "BEGIN TRANSACTION READ ONLY;")
# identity + alembic + discovery + 8 metrics = 11
Static-Check "all_sql_readonly" ($readonlyBlocks.Count -eq 11)
$timeoutBlocks = [regex]::Matches($auditText,
  "statement_timeout = '30s'")
Static-Check "all_sql_timeout" ($timeoutBlocks.Count -eq 11)
foreach ($banned in @("INSERT INTO", "UPDATE ", "DELETE FROM",
                      "DROP TABLE", "ALTER TABLE",
                      "CREATE TABLE", "TRUNCATE", "compose up",
                      "docker start", "docker stop")) {
  Static-Check ("banned_absent_" + $banned) `
    (-not $auditText.Contains($banned))
}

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
      "quant2_fund_nav" = "nav_date:date;source:character varying;event_time:timestamp with time zone;available_at:timestamp with time zone;available_at_basis:character varying;fetched_at:timestamp with time zone"
      "quant2_etf_daily" = "trade_date:date;source:character varying;event_time:timestamp with time zone;available_at:timestamp with time zone;fetched_at:timestamp with time zone"
      "quant2_index_daily" = "trade_date:date;source:character varying;event_time:timestamp with time zone;available_at:timestamp with time zone;fetched_at:timestamp with time zone"
      "quant2_stock_daily" = "trade_date:date;source:character varying;event_time:timestamp with time zone;available_at:timestamp with time zone;fetched_at:timestamp with time zone"
      "quant2_fund_holdings" = "report_period:character varying;disclosed_on:date;source:character varying;market:character varying;fetched_at:timestamp with time zone"
      "quant2_news_items" = "source_id:character varying;published_at:timestamp with time zone;published_at_basis:character varying;fetched_at:timestamp with time zone;available_at:timestamp with time zone;available_at_basis:character varying;ingestion_mode:character varying"
      "quant2_news_entity_links" = "news_id:character varying;entity_type:character varying;entity_id:character varying;relation_type:character varying;data_as_of:date;valid_from:timestamp with time zone;valid_to:timestamp with time zone;available_at:timestamp with time zone;available_at_basis:character varying;created_at:timestamp with time zone"
      "quant2_news_fund_impacts" = "news_id:character varying;fund_code:character varying;security_id:character varying;signal_eligible:boolean;signal_created_at:timestamp with time zone;available_at:timestamp with time zone;available_at_basis:character varying;execution_date:date;confirm_date:date;calendar_basis:character varying;created_at:timestamp with time zone"
    }
    foreach ($t in $contract.Keys) {
      if ($scenario -eq "missing_table" -and
          $t -eq "quant2_fund_nav") { continue }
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
                     "B5-05","B5-06","B5-07","B5-08")) {
    if ($sql.Contains("METRIC|" + $mid + "|")) {
      if ($scenario -eq "metric_timeout" -and $mid -eq "B5-03") {
        Start-Sleep -Seconds 6
      }
      if ($scenario -eq "partial_metric_failure" -and
          $mid -eq "B5-04") {
        [Console]::Error.WriteLine("shim_metric_failure")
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
             "B5B6_AUDIT_SUMMARY=PARTIAL")
    Ban = @("CONTRACT_INCONSISTENCY_FOUND") }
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

$oldPath = $env:PATH
$oldLocalAppData = $env:LOCALAPPDATA
$passed = 0; $failed = 0
foreach ($name in $scenarios.Keys) {
  $spec = $scenarios[$name]
  $callLog = Join-Path $root ("calls-" + $name + ".log")
  $env:B5B6_SHIM_SCENARIO = $name
  $env:B5B6_SHIM_LOG = $callLog
  $env:B5B6_SHIM_WORKDIR = $projDir
  $env:PATH = $shimDir + ";" + $oldPath
  $env:LOCALAPPDATA = $logBase
  $ErrorActionPreference = "Continue"
  $output = & powershell -NoProfile -ExecutionPolicy Bypass `
    -File $AuditScript -ProjectDir $projDir `
    -DockerTimeoutSec $spec.Timeout 2>&1 | Out-String
  $code = $LASTEXITCODE
  $ErrorActionPreference = "Stop"
  $problems = @()
  if (-not (Test-Path -LiteralPath $callLog)) {
    $problems += "shim_not_hit"
  } else {
    $calls = [System.IO.File]::ReadAllText($callLog)
    if (-not $calls.Contains("ps -aq")) {
      $problems += "shim_first_call_not_ps"
    }
  }
  if ($code -ne $spec.Exit) {
    $problems += ("exit=" + $code + "_expected=" + $spec.Exit)
  }
  foreach ($need in @($spec.Need)) {
    if (-not $output.Contains($need)) {
      $problems += ("missing:" + $need)
    }
  }
  foreach ($ban in @($spec.Ban)) {
    if ($output.Contains($ban)) {
      $problems += ("banned_present:" + $ban)
    }
  }
  if ($output.Contains("PASS")) {
    $problems += "global_pass_token_present"
  }
  if ($problems.Count -eq 0) {
    $passed += 1
    Write-Host ("scenario=" + $name + " result=ok exit=" + $code)
  } else {
    $failed += 1
    Write-Host ("scenario=" + $name + " result=FAIL " +
      ($problems -join ","))
    Write-Host $output
  }
}
$env:PATH = $oldPath
$env:LOCALAPPDATA = $oldLocalAppData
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
