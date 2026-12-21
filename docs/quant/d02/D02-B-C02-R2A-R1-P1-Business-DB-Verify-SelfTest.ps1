# D02-B-C02-R2a-R1-P1 PS5.1 regression harness for the business
# DB read-only verification script. Owner PC only: it shims a
# fake docker.cmd on PATH (canned inspect JSON + psql rows), so
# NO real container, database or service is touched. Run:
#   powershell -NoProfile -ExecutionPolicy Bypass -File `
#     .\D02-B-C02-R2A-R1-P1-Business-DB-Verify-SelfTest.ps1
# Expected final line: SELFTEST_RESULT=PASS scenarios=9
param(
  [string]$MainScript = (Join-Path $PSScriptRoot `
    "D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1")
)
$ErrorActionPreference = "Stop"
$WorkRoot = Join-Path $env:TEMP ("lianghua-dbverify-selftest-" +
  (Get-Date -Format "yyyyMMddHHmmss"))
$ShimDir = Join-Path $WorkRoot "shim"
New-Item -ItemType Directory -Force -Path $ShimDir | Out-Null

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
  "findstr /R `"^`" > `"%SHIM_DIR%\stdin.txt`"",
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
Set-Content -Path (Join-Path $ShimDir "docker.cmd") `
  -Encoding ASCII -Value $shimLines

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
  Set-Content -Path (Join-Path $ShimDir ("inspect-" + $Id + ".json")) `
    -Encoding UTF8 -Value $jsonText
}
function Write-Rows($FileName, $RowLines) {
  Set-Content -Path (Join-Path $ShimDir $FileName) `
    -Encoding ASCII -Value $RowLines
}
$script:FailCount = 0
function Run-Scenario($ScenarioName, $ProjectDirPath,
                      $ExpectedStatus, $ExpectedExit) {
  $env:SHIM_DIR = $ShimDir
  $savedPath = $env:PATH
  $env:PATH = $ShimDir + ";" + $savedPath
  try {
    $outLines = @(& powershell -NoProfile -ExecutionPolicy Bypass `
      -File $MainScript -ProjectDir $ProjectDirPath 2>&1)
    $exitCode = $LASTEXITCODE
  } finally { $env:PATH = $savedPath }
  $joined = $outLines -join "`n"
  $statusOk = $joined.Contains(
    "BUSINESS_DB_AUDIT_STATUS=" + $ExpectedStatus)
  $exitOk = ($exitCode -eq $ExpectedExit)
  if ($statusOk -and $exitOk) {
    Write-Host ("SCENARIO PASS " + $ScenarioName +
                " status=" + $ExpectedStatus)
  } else {
    $script:FailCount += 1
    Write-Host ("SCENARIO FAIL " + $ScenarioName +
                " expected=" + $ExpectedStatus + "/" +
                $ExpectedExit + " actual_exit=" + $exitCode)
    Write-Host $joined
  }
  return $joined
}

$ProjDir = Join-Path $WorkRoot "lianghua-s023-review"
New-Item -ItemType Directory -Force -Path $ProjDir | Out-Null
Write-Rows "identity.txt" @(
  "IDENTITY|private_fund_manager|pfm")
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

# 1 unique correct business container
$env:SHIM_ID_LIST = "idgood"
Write-Inspect "idgood" "lianghua-s023-db-1" "postgres:16" $true `
  "lianghua-s023" "db" $ProjDir
[void](Run-Scenario "unique_correct" $ProjDir `
  "VERIFIED_READONLY" 0)
# 2 unique WRONG container (single postgres, wrong labels):
#   must never be selected by fallback
$env:SHIM_ID_LIST = "idwrong"
Write-Inspect "idwrong" "other-db-1" "postgres:16" $true `
  "other-project" "db" $ProjDir
[void](Run-Scenario "unique_wrong_no_fallback" $ProjDir `
  "IDENTITY_MISMATCH" 2)
# 3 multiple postgres containers, one exact-label business db;
#   also proves candidate array survives regex -match use
$env:SHIM_ID_LIST = "idgood idwrong"
$joinedMulti = Run-Scenario "multiple_postgres" $ProjDir `
  "VERIFIED_READONLY" 0
if (-not $joinedMulti.Contains("postgres_image_containers=2")) {
  $script:FailCount += 1
  Write-Host "SCENARIO FAIL regex_candidate_array_intact"
} else {
  Write-Host "SCENARIO PASS regex_candidate_array_intact"
}
# 4 business container stopped
$env:SHIM_ID_LIST = "idstop"
Write-Inspect "idstop" "lianghua-s023-db-1" "postgres:16" $false `
  "lianghua-s023" "db" $ProjDir
[void](Run-Scenario "business_container_stopped" $ProjDir `
  "NOT_ACCESSIBLE" 2)
# 5 working directory mismatch
$env:SHIM_ID_LIST = "idwd"
Write-Inspect "idwd" "lianghua-s023-db-1" "postgres:16" $true `
  "lianghua-s023" "db" (Join-Path $WorkRoot "somewhere-else")
[void](Run-Scenario "working_dir_mismatch" $ProjDir `
  "IDENTITY_MISMATCH" 2)
# 6 labels missing entirely
$env:SHIM_ID_LIST = "idnolab"
Write-Inspect "idnolab" "plain-postgres" "postgres:16" $true `
  $null $null $null
[void](Run-Scenario "labels_missing" $ProjDir `
  "IDENTITY_MISMATCH" 2)
# 7 Chinese path + 8 path with spaces (combined dir name)
$CnName = ([string][char]0x66F9 + [string][char]0x5929 +
  [string][char]0x8D6B + " review dir")
$CnDir = Join-Path $WorkRoot $CnName
New-Item -ItemType Directory -Force -Path $CnDir | Out-Null
$env:SHIM_ID_LIST = "idcn"
Write-Inspect "idcn" "lianghua-s023-db-1" "postgres:16" $true `
  "lianghua-s023" "db" $CnDir
[void](Run-Scenario "chinese_path_with_spaces" $CnDir `
  "VERIFIED_READONLY" 0)
# 9 static: no automatic-variable collision in main script
$mainText = Get-Content -LiteralPath $MainScript -Raw
if ($mainText -match "(?i)\`$matches\b") {
  $script:FailCount += 1
  Write-Host "SCENARIO FAIL automatic_variable_matches_absent"
} else {
  Write-Host "SCENARIO PASS automatic_variable_matches_absent"
}
Write-Host ("work_root=" + $WorkRoot)
if ($script:FailCount -eq 0) {
  Write-Host "SELFTEST_RESULT=PASS scenarios=9"
  exit 0
}
Write-Host ("SELFTEST_RESULT=FAIL failures=" + $script:FailCount)
exit 1
