# D02-B-C02-R2a-R1-P2 PS5.1 regression harness for the business
# DB read-only verification script. Owner PC only: it shims a
# fake docker.cmd on PATH (canned inspect JSON + psql rows), so
# NO real container, database or service is touched. Run:
#   powershell -NoProfile -ExecutionPolicy Bypass -File `
#     .\D02-B-C02-R2A-R1-P1-Business-DB-Verify-SelfTest.ps1
# Each dynamic scenario is executed and counted separately; the
# summary numbers come from actual execution, never hard-coded.
# The shim records every docker exec target container and the
# harness verifies it equals the expected container (or that no
# exec happened). Simulated JSON is UTF-8 without BOM, as real
# docker inspect emits. ASCII only in this file.
param(
  [string]$MainScript = (Join-Path $PSScriptRoot `
    "D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1")
)
$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$WorkRoot = Join-Path $env:TEMP ("lianghua-dbverify-selftest-" +
  (Get-Date -Format "yyyyMMddHHmmss"))
$ShimDir = Join-Path $WorkRoot "shim"
New-Item -ItemType Directory -Force -Path $ShimDir | Out-Null
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

$shimLines = @(
  "@echo off",
  "if `"%~1`"==`"ps`" goto dps",
  "if `"%~1`"==`"inspect`" goto dins",
  "if `"%~1`"==`"exec`" goto dexec",
  "exit /b 9",
  ":dps",
  "for %%i in (%SHIM_ID_LIST%) do echo %%i",
  "exit /b 0",
  ":dins",
  "type `"%SHIM_DIR%\inspect-%~2.json`"",
  "exit /b 0",
  ":dexec",
  "echo %~3>`"%SHIM_DIR%\exec_target.txt`"",
  "echo %~3>>`"%SHIM_DIR%\exec_targets_all.txt`"",
  "findstr /R `"^`" > `"%SHIM_DIR%\stdin.txt`"",
  "if `"%SHIM_FAIL_SQL%`"==`"1`" exit /b 1",
  "findstr /C:`"current_database`" `"%SHIM_DIR%\stdin.txt`" >nul",
  "if not errorlevel 1 goto dident",
  "findstr /C:`"information_schema`" `"%SHIM_DIR%\stdin.txt`" >nul",
  "if not errorlevel 1 goto ddisc",
  "type `"%SHIM_DIR%\count.txt`"",
  "exit /b 0",
  ":dident",
  "type `"%SHIM_DIR%\identity.txt`"",
  "exit /b 0",
  ":ddisc",
  "type `"%SHIM_DIR%\discover.txt`"",
  "exit /b 0"
)
[System.IO.File]::WriteAllText(
  (Join-Path $ShimDir "docker.cmd"),
  (($shimLines -join "`r`n") + "`r`n"),
  [System.Text.Encoding]::ASCII)

function Write-NoBom($Path, $Text) {
  [System.IO.File]::WriteAllText($Path, $Text, $Utf8NoBom)
}
function Write-Inspect($Id, $Name, $Image, $Running,
                       $Proj, $Svc, $WorkDir) {
  $labelsObj = [pscustomobject]@{}
  if ($null -ne $Proj) {
    $labelsObj | Add-Member -NotePropertyName `
      "com.docker.compose.project" -NotePropertyValue $Proj
  }
  if ($null -ne $Svc) {
    $labelsObj | Add-Member -NotePropertyName `
      "com.docker.compose.service" -NotePropertyValue $Svc
  }
  if ($null -ne $WorkDir) {
    $labelsObj | Add-Member -NotePropertyName `
      "com.docker.compose.project.working_dir" `
      -NotePropertyValue $WorkDir
  }
  $obj = [pscustomobject]@{
    Id = $Id; Name = ("/" + $Name)
    Config = [pscustomobject]@{ Image = $Image; Labels = $labelsObj }
    State = [pscustomobject]@{ Running = $Running }
  }
  $jsonText = $obj | ConvertTo-Json -Depth 6 -Compress
  Write-NoBom (Join-Path $ShimDir ("inspect-" + $Id + ".json")) `
    ($jsonText + "`n")
}
function Write-Rows($FileName, $RowLines) {
  Write-NoBom (Join-Path $ShimDir $FileName) `
    (($RowLines -join "`n") + "`n")
}
function Reset-Rows {
  $env:SHIM_FAIL_SQL = "0"
  Write-Rows "identity.txt" @("IDENTITY|private_fund_manager|pfm")
  Write-Rows "discover.txt" @(
    "TABLE|alembic_version", "TABLE|quant2_fund_holdings",
    "TABLE|quant2_fund_nav", "TABLE|quant2_funds",
    "TABLE|quant2_news_entity_links", "TABLE|quant2_news_items",
    "COLUMN|quant2_funds|code", "COLUMN|quant2_funds|name")
  Write-Rows "count.txt" @(
    "DB_SIZE|10 MB", "ALEMBIC|0009_quant2_s023",
    "COUNT|quant2_funds|30915", "COUNT|quant2_fund_nav|0",
    "COUNT|quant2_fund_holdings|268", "COUNT|quant2_news_items|40",
    "COUNT|quant2_news_entity_links|97",
    "FUNDS_DETAIL|distinct_code=30915|missing_name=0")
}

$script:ScenarioCount = 0
$script:PassCount = 0
$script:FailCount = 0
function Run-Scenario($ScenarioName, $ProjectDirPath,
                      $ExpectedStatus, $ExpectedExit,
                      $ExpectedContainer, $ExpectedSubstring) {
  $script:ScenarioCount += 1
  foreach ($f in @("exec_target.txt", "exec_targets_all.txt",
                   "stdin.txt")) {
    $fp = Join-Path $ShimDir $f
    if (Test-Path -LiteralPath $fp) {
      Remove-Item -LiteralPath $fp -Force
    }
  }
  $env:SHIM_DIR = $ShimDir
  $savedPath = $env:PATH
  $env:PATH = $ShimDir + ";" + $savedPath
  try {
    $outLines = @(& powershell -NoProfile -ExecutionPolicy Bypass `
      -File $MainScript -ProjectDir $ProjectDirPath 2>&1)
    $exitCode = $LASTEXITCODE
  } finally { $env:PATH = $savedPath }
  $joined = $outLines -join "`n"
  $actualStatus = "NONE"
  $statusMatch = [regex]::Match($joined,
    "BUSINESS_DB_AUDIT_STATUS=([A-Z_]+)")
  if ($statusMatch.Success) {
    $actualStatus = $statusMatch.Groups[1].Value
  }
  $selectedContainer = "none"
  $targetFile = Join-Path $ShimDir "exec_targets_all.txt"
  if (Test-Path -LiteralPath $targetFile) {
    $targets = @(Get-Content -LiteralPath $targetFile |
      ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if ($targets.Count -gt 0) {
      $selectedContainer = ($targets | Select-Object -Unique) `
        -join ","
    }
  }
  $expectedSelected = $ExpectedContainer
  if (-not $expectedSelected) { $expectedSelected = "none" }
  $ok = ($actualStatus -eq $ExpectedStatus) -and
        ($exitCode -eq $ExpectedExit) -and
        ($selectedContainer -eq $expectedSelected)
  if ($ExpectedSubstring -and
      -not $joined.Contains($ExpectedSubstring)) { $ok = $false }
  $result = "FAIL"
  if ($ok) { $result = "PASS"; $script:PassCount += 1 }
  else { $script:FailCount += 1 }
  Write-Host ("scenario=" + $ScenarioName +
    " expected_status=" + $ExpectedStatus +
    " actual_status=" + $actualStatus +
    " expected_exit_code=" + $ExpectedExit +
    " actual_exit_code=" + $exitCode +
    " selected_container=" + $selectedContainer +
    " result=" + $result)
  if (-not $ok) { Write-Host $joined }
  return $joined
}

$ProjDir = Join-Path $WorkRoot "lianghua-s023-review"
New-Item -ItemType Directory -Force -Path $ProjDir | Out-Null
$Good = "lianghua-s023-db-1"

# 1 unique correct business container
Reset-Rows
$env:SHIM_ID_LIST = "idgood"
Write-Inspect "idgood" $Good "postgres:16" $true `
  "lianghua-s023" "db" $ProjDir
[void](Run-Scenario "unique_correct" $ProjDir `
  "VERIFIED_READONLY" 0 $Good "")
# 2 unique WRONG container: never selected by fallback, no exec
Reset-Rows
$env:SHIM_ID_LIST = "idwrong"
Write-Inspect "idwrong" "other-db-1" "postgres:16" $true `
  "other-project" "db" $ProjDir
[void](Run-Scenario "unique_wrong" $ProjDir `
  "IDENTITY_MISMATCH" 2 "" "")
# 3 multiple postgres, exec must hit the exact-label container
Reset-Rows
$env:SHIM_ID_LIST = "idgood idwrong"
Write-Inspect "idgood" $Good "postgres:16" $true `
  "lianghua-s023" "db" $ProjDir
[void](Run-Scenario "multiple_postgres" $ProjDir `
  "VERIFIED_READONLY" 0 $Good "postgres_image_containers=2")
# 4 business container stopped: not started, no exec
Reset-Rows
$env:SHIM_ID_LIST = "idstop"
Write-Inspect "idstop" $Good "postgres:16" $false `
  "lianghua-s023" "db" $ProjDir
[void](Run-Scenario "business_container_stopped" $ProjDir `
  "NOT_ACCESSIBLE" 2 "" "")
# 5 working directory mismatch
Reset-Rows
$env:SHIM_ID_LIST = "idwd"
Write-Inspect "idwd" $Good "postgres:16" $true `
  "lianghua-s023" "db" (Join-Path $WorkRoot "somewhere-else")
[void](Run-Scenario "working_dir_mismatch" $ProjDir `
  "IDENTITY_MISMATCH" 2 "" "")
# 6 labels missing entirely
Reset-Rows
$env:SHIM_ID_LIST = "idnolab"
Write-Inspect "idnolab" "plain-postgres" "postgres:16" $true `
  $null $null $null
[void](Run-Scenario "labels_missing" $ProjDir `
  "IDENTITY_MISMATCH" 2 "" "")
# 7 Chinese path only (no spaces)
Reset-Rows
$CnName = ([string][char]0x66F9 + [string][char]0x5929 +
  [string][char]0x8D6B)
$CnDir = Join-Path $WorkRoot $CnName
New-Item -ItemType Directory -Force -Path $CnDir | Out-Null
$env:SHIM_ID_LIST = "idcn"
Write-Inspect "idcn" $Good "postgres:16" $true `
  "lianghua-s023" "db" $CnDir
[void](Run-Scenario "chinese_path" $CnDir `
  "VERIFIED_READONLY" 0 $Good "")
# 8 space path only (ASCII with spaces)
Reset-Rows
$SpaceDir = Join-Path $WorkRoot "review dir with spaces"
New-Item -ItemType Directory -Force -Path $SpaceDir | Out-Null
$env:SHIM_ID_LIST = "idspace"
Write-Inspect "idspace" $Good "postgres:16" $true `
  "lianghua-s023" "db" $SpaceDir
[void](Run-Scenario "space_path" $SpaceDir `
  "VERIFIED_READONLY" 0 $Good "")
# 9 Chinese + space combined path
Reset-Rows
$CnSpaceDir = Join-Path $WorkRoot ($CnName + " review")
New-Item -ItemType Directory -Force -Path $CnSpaceDir | Out-Null
$env:SHIM_ID_LIST = "idcnspace"
Write-Inspect "idcnspace" $Good "postgres:16" $true `
  "lianghua-s023" "db" $CnSpaceDir
[void](Run-Scenario "chinese_space_path" $CnSpaceDir `
  "VERIFIED_READONLY" 0 $Good "")
# 10 database identity mismatch (exec happened, read-back fails)
Reset-Rows
Write-Rows "identity.txt" @("IDENTITY|some_other_db|pfm")
$env:SHIM_ID_LIST = "idgood"
Write-Inspect "idgood" $Good "postgres:16" $true `
  "lianghua-s023" "db" $ProjDir
[void](Run-Scenario "db_identity_mismatch" $ProjDir `
  "IDENTITY_MISMATCH" 2 $Good "")
# 11 Alembic version mismatch (real value reported, no migrate)
Reset-Rows
Write-Rows "count.txt" @(
  "DB_SIZE|10 MB", "ALEMBIC|9999_unknown_revision",
  "COUNT|quant2_funds|30915", "COUNT|quant2_fund_nav|0",
  "COUNT|quant2_fund_holdings|268", "COUNT|quant2_news_items|40",
  "COUNT|quant2_news_entity_links|97",
  "FUNDS_DETAIL|distinct_code=30915|missing_name=0")
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "alembic_version_mismatch" $ProjDir `
  "VERSION_MISMATCH" 2 $Good "9999_unknown_revision")
# 12 required table missing
Reset-Rows
Write-Rows "discover.txt" @(
  "TABLE|alembic_version", "TABLE|quant2_fund_holdings",
  "TABLE|quant2_funds", "TABLE|quant2_news_entity_links",
  "TABLE|quant2_news_items",
  "COLUMN|quant2_funds|code", "COLUMN|quant2_funds|name")
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "required_table_missing" $ProjDir `
  "SCHEMA_MISMATCH" 2 $Good "quant2_fund_nav")
# 13 SQL query failure
Reset-Rows
$env:SHIM_FAIL_SQL = "1"
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "sql_query_failed" $ProjDir `
  "QUERY_FAILED" 2 $Good "")
Reset-Rows

# Independent static check (not a dynamic scenario): no
# automatic-variable assignment / collision in the main script.
$script:StaticCount = 0
$script:StaticFailCount = 0
$mainText = Get-Content -LiteralPath $MainScript -Raw
$autoVars = @("matches", "error", "host", "profile", "pid",
  "home", "lastexitcode", "psversiontable", "foreach",
  "switch", "input", "args", "myinvocation", "pscmdlet",
  "executioncontext", "pscommandpath", "psscriptroot")
foreach ($autoVar in $autoVars) {
  $script:StaticCount += 1
  $pattern = "(?im)^\s*\$" + $autoVar + "\s*="
  if ($mainText -match $pattern) {
    $script:StaticFailCount += 1
    Write-Host ("automatic_variable_static_check FAIL " +
      "variable=" + $autoVar)
  }
}
$script:StaticCount += 1
if ($mainText -match "(?i)\`$matches\b") {
  $script:StaticFailCount += 1
  Write-Host "automatic_variable_static_check FAIL variable=matches_anywhere"
} else {
  Write-Host ("automatic_variable_static_check PASS " +
    "static_checks=" + $script:StaticCount)
}

Write-Host ("work_root=" + $WorkRoot)
if ($script:FailCount -eq 0 -and $script:StaticFailCount -eq 0) {
  Write-Host ("SELFTEST_RESULT=PASS scenarios=" +
    $script:ScenarioCount + " passed=" + $script:PassCount +
    " failed=" + $script:FailCount +
    " static_checks=" + $script:StaticCount +
    " static_failed=" + $script:StaticFailCount)
  exit 0
}
Write-Host ("SELFTEST_RESULT=FAIL scenarios=" +
  $script:ScenarioCount + " passed=" + $script:PassCount +
  " failed=" + $script:FailCount +
  " static_checks=" + $script:StaticCount +
  " static_failed=" + $script:StaticFailCount)
exit 1
