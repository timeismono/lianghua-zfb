# D02-B-C02 W1 one-click acceptance entry (owner PC,
# Windows PowerShell 5.1). ASCII only.
#
# One invocation runs every W1 gate in order and stops at the
# first failure:
#   1. PowerShell is exactly 5.1 (a PS7 run never substitutes).
#   2. Candidate lock: git HEAD equals the externally supplied
#      full SHA and no tracked file is modified.
#   3. Alembic head expectation is exactly
#      0030_quant2_c07_c08_industry_commodity.
#   4. LF-normalized SHA256 of the three acceptance scripts
#      (Docker acceptance, business DB read-only verify,
#      business DB verify selftest) equals the externally
#      supplied values. This entry script's own LF SHA256 is
#      logged and bound by the candidate lock above.
#   5. SelfTest child: exit code 0, child stderr empty, and
#      exactly one SELFTEST_RESULT=PASS summary locked to
#      exactly 34 scenarios, 34 passed, 52 static checks
#      and zero failures, with the scenario name set in
#      the child output exactly equal to the locked
#      34-name set below (27 prior + 7 alembic allow-set
#      contract scenarios; 51 prior static checks + 1
#      alembic contract check). A deleted or renamed scenario
#      or static check can never pass by shrinking the
#      denominator.
#   6. Docker acceptance -PreflightOnly child: exit code 0,
#      child stderr empty, exactly one
#      D02BC02_DOCKER_POSTGRESQL_PREFLIGHT_PASS, no FAIL
#      marker, and its log file exists, contains the PASS
#      marker exactly once, and reports the same manifest
#      SHA256 as the child output.
# W1_ENTRY_PASS prints exactly once and only after all gates
# pass; every other path prints W1_ENTRY_FAIL exactly once and
# exits nonzero. There is no unconditional PASS.
# Scope honesty: this entry proves the PS5.1 selftest and the
# Docker preflight only. It does NOT run the full 246-node
# Docker acceptance and does NOT verify the business database;
# those remain separate owner steps after review.
param(
  [string]$ProjectDir = "",
  [string]$ExpectedGitSha = "",
  [string]$ExpectedHead = "0030_quant2_c07_c08_industry_commodity",
  [string]$ExpectedDockerScriptSha256 = "",
  [string]$ExpectedReadOnlyScriptSha256 = "",
  [string]$ExpectedSelfTestScriptSha256 = ""
)
$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
if (-not $ProjectDir) {
  $ProjectDir = Join-Path $env:USERPROFILE "lianghua-s023-review"
}
$ProjectDir = $ProjectDir.TrimEnd("\", "/")
$Stamp = Get-Date -Format "yyyyMMddHHmmss"
$Rand = Get-Random -Minimum 100000 -Maximum 999999
$LogBase = $env:LOCALAPPDATA
if (-not $LogBase) { $LogBase = $env:TEMP }
$LogDir = Join-Path $LogBase ("lianghua-d02bc02-w1\" +
  $Stamp + "-" + $Rand)
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$script:EntryLog = Join-Path $LogDir "w1-entry.log"
$script:EntryFinished = $false
function Log-Line($Text) {
  $line = "[" + (Get-Date -Format "HH:mm:ss") + "] " + $Text
  Write-Host $line
  [System.IO.File]::AppendAllText($script:EntryLog,
    $line + "`r`n", (New-Object System.Text.UTF8Encoding($false)))
}
function Finish-Entry($Passed, $Reason) {
  if ($script:EntryFinished) {
    if ($Passed) { return 0 } else { return 1 }
  }
  $script:EntryFinished = $true
  if ($Reason) { Log-Line ("reason=" + $Reason) }
  if ($Passed) {
    Log-Line "W1_ENTRY_PASS"
    Log-Line ("log=" + $script:EntryLog)
    return 0
  }
  Log-Line "W1_ENTRY_FAIL"
  Log-Line ("log=" + $script:EntryLog)
  return 1
}
function Assert-Entry($Condition, $Name) {
  if (-not $Condition) {
    throw ("ASSERT FAILED: " + $Name)
  }
  Log-Line ("ASSERT PASS: " + $Name)
}
function Get-LfSha256($Path) {
  $bytes = [System.IO.File]::ReadAllBytes($Path)
  $out = New-Object System.Collections.Generic.List[byte]
  for ($i = 0; $i -lt $bytes.Length; $i++) {
    if ($bytes[$i] -eq 13) {
      if (($i + 1) -lt $bytes.Length -and
          $bytes[$i + 1] -eq 10) { $i++ }
      $out.Add(10)
    } else {
      $out.Add($bytes[$i])
    }
  }
  $sha = [System.Security.Cryptography.SHA256]::Create()
  try {
    $digest = $sha.ComputeHash($out.ToArray())
  } finally { $sha.Dispose() }
  return (($digest | ForEach-Object {
    $_.ToString("x2") }) -join "")
}
function Quote-NativeArg([string]$Arg) {
  if ($Arg.Contains('"') -or $Arg.Contains("`r") -or
      $Arg.Contains("`n")) {
    throw "native argument contains quote or newline"
  }
  if ($Arg -match '\s' -or $Arg -eq "") {
    $escaped = $Arg -replace '(\\+)$', '$1$1'
    return ('"' + $escaped + '"')
  }
  return $Arg
}
function Invoke-EntryChild {
  param(
    [string]$Name,
    [string]$FilePath,
    [string[]]$Arguments,
    [int]$TimeoutSec = 900
  )
  Log-Line ("=== " + $Name + " ===")
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = $FilePath
  $psi.Arguments = (($Arguments | ForEach-Object {
    Quote-NativeArg $_ }) -join " ")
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
    throw ("STEP FAILED TO START: " + $Name + " " +
      $_.Exception.Message)
  }
  $outStream = New-Object System.IO.MemoryStream
  $errStream = New-Object System.IO.MemoryStream
  $outTask = $proc.StandardOutput.BaseStream.CopyToAsync($outStream)
  $errTask = $proc.StandardError.BaseStream.CopyToAsync($errStream)
  try { $proc.StandardInput.Close() } catch { }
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
  foreach ($line in ($stdout -split "`r?`n")) {
    if ($line -ne "") { Log-Line ($Name + "_stdout: " + $line) }
  }
  foreach ($line in ($stderr -split "`r?`n")) {
    if ($line -ne "") { Log-Line ($Name + "_stderr: " + $line) }
  }
  Log-Line ("exit=" + $exitCode + " step=" + $Name +
    " timed_out=" + $timedOut)
  return [pscustomobject]@{
    ExitCode = $exitCode; StdOut = $stdout
    StdErr = $stderr; TimedOut = $timedOut }
}
function Count-Occurrences($Text, $Needle) {
  if (-not $Text) { return 0 }
  return ([regex]::Matches($Text, [regex]::Escape($Needle))).Count
}
function Invoke-W1AcceptanceEntry {
  Log-Line "D02-B-C02 W1 one-click acceptance entry"
  Log-Line ("powershell_version=" +
    $PSVersionTable.PSVersion.ToString())
  Log-Line ("project_dir=" + $ProjectDir)
  Log-Line ("entry_log=" + $script:EntryLog)
  Assert-Entry ($PSVersionTable.PSVersion.Major -eq 5 -and
    $PSVersionTable.PSVersion.Minor -eq 1) `
    "powershell is exactly 5.1"
  Assert-Entry (Test-Path -LiteralPath $ProjectDir) `
    "project dir exists"
  Assert-Entry ($ExpectedGitSha -match '^[0-9a-fA-F]{40}$') `
    "ExpectedGitSha is a full 40-hex commit SHA"
  Assert-Entry ($ExpectedHead -eq
    "0030_quant2_c07_c08_industry_commodity") `
    "ExpectedHead is exactly 0030_quant2_c07_c08_industry_commodity"
  foreach ($pair in @(
      @("ExpectedDockerScriptSha256",
        $ExpectedDockerScriptSha256),
      @("ExpectedReadOnlyScriptSha256",
        $ExpectedReadOnlyScriptSha256),
      @("ExpectedSelfTestScriptSha256",
        $ExpectedSelfTestScriptSha256))) {
    Assert-Entry ($pair[1] -match '^[0-9a-fA-F]{64}$') `
      ($pair[0] + " is a full 64-hex SHA256")
  }
  $gitFound = @(Get-Command git -All -CommandType Application `
    -ErrorAction SilentlyContinue)
  Assert-Entry ($gitFound.Count -ge 1) "git command found"
  $gitExe = [string]$gitFound[0].Source
  Assert-Entry ($gitExe.ToLowerInvariant().EndsWith(".exe")) `
    "git command is an exe"
  $headResult = Invoke-EntryChild "candidate_git_head" $gitExe @(
    "-C", $ProjectDir, "rev-parse", "HEAD") 120
  Assert-Entry ($headResult.ExitCode -eq 0) `
    "git rev-parse HEAD exit 0"
  $actualGitSha = $headResult.StdOut.Trim().ToLowerInvariant()
  Log-Line ("candidate_git_sha=" + $actualGitSha)
  Assert-Entry ($actualGitSha -eq
    $ExpectedGitSha.ToLowerInvariant()) `
    "git HEAD equals ExpectedGitSha"
  $statusResult = Invoke-EntryChild "candidate_git_status" `
    $gitExe @("-C", $ProjectDir, "status", "--porcelain",
      "--untracked-files=no") 120
  Assert-Entry ($statusResult.ExitCode -eq 0) `
    "git status exit 0"
  Assert-Entry ($statusResult.StdOut.Trim() -eq "") `
    "no tracked working-tree modifications"
  $scriptDir = Join-Path $ProjectDir "docs\quant\d02"
  $dockerScript = Join-Path $scriptDir `
    "D02-B-C02-Docker-PG-Acceptance.ps1"
  $readOnlyScript = Join-Path $scriptDir `
    "D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1"
  $selfTestScript = Join-Path $scriptDir `
    "D02-B-C02-R2A-R1-P1-Business-DB-Verify-SelfTest.ps1"
  foreach ($pair in @(
      @("docker_script", $dockerScript,
        $ExpectedDockerScriptSha256),
      @("readonly_script", $readOnlyScript,
        $ExpectedReadOnlyScriptSha256),
      @("selftest_script", $selfTestScript,
        $ExpectedSelfTestScriptSha256))) {
    Assert-Entry (Test-Path -LiteralPath $pair[1]) `
      ($pair[0] + " exists")
    $actualSha = Get-LfSha256 $pair[1]
    Log-Line ($pair[0] + "_lf_sha256=" + $actualSha)
    Assert-Entry ($actualSha -eq
      $pair[2].ToLowerInvariant()) `
      ($pair[0] + " LF SHA256 equals expected")
  }
  Log-Line ("entry_script_lf_sha256=" +
    (Get-LfSha256 $PSCommandPath))
  $powershellExe = Join-Path $PSHOME "powershell.exe"
  Assert-Entry (Test-Path -LiteralPath $powershellExe) `
    "powershell.exe exists in PSHOME"
  $selfTest = Invoke-EntryChild "selftest" $powershellExe @(
    "-NoProfile", "-ExecutionPolicy", "Bypass",
    "-File", $selfTestScript) 900
  Assert-Entry (-not $selfTest.TimedOut) "selftest not timed out"
  Assert-Entry ($selfTest.ExitCode -eq 0) "selftest exit code 0"
  Assert-Entry ($selfTest.StdErr.Trim() -eq "") `
    "selftest child stderr empty"
  Assert-Entry ((Count-Occurrences $selfTest.StdOut `
    "SELFTEST_RESULT=PASS") -eq 1) `
    "exactly one SELFTEST_RESULT=PASS"
  Assert-Entry ((Count-Occurrences $selfTest.StdOut `
    "SELFTEST_RESULT=FAIL") -eq 0) `
    "no SELFTEST_RESULT=FAIL"
  $summaryMatch = [regex]::Match($selfTest.StdOut,
    "SELFTEST_RESULT=PASS scenarios=(\d+) passed=(\d+) " +
    "failed=0 static_checks=(\d+) static_failed=0")
  Assert-Entry ($summaryMatch.Success) `
    "selftest summary counts parse with zero failures"
  $scenarioTotal = [int]$summaryMatch.Groups[1].Value
  $scenarioPassed = [int]$summaryMatch.Groups[2].Value
  $staticTotal = [int]$summaryMatch.Groups[3].Value
  Assert-Entry ($scenarioTotal -eq 34) `
    "selftest scenarios exactly 34"
  Assert-Entry ($scenarioPassed -eq 34) `
    "selftest passed exactly 34"
  Assert-Entry ($staticTotal -eq 52) `
    "selftest static_checks exactly 52"
  $expectedScenarioNames = @(
    "unique_correct", "unique_wrong", "multiple_postgres",
    "business_container_stopped", "working_dir_mismatch",
    "labels_missing", "chinese_path", "space_path",
    "chinese_space_path", "db_identity_mismatch",
    "alembic_version_mismatch", "required_table_missing",
    "sql_query_failed", "multiple_exact_labels",
    "required_column_missing", "container_env_mismatch",
    "container_env_missing", "sql_stderr_on_success",
    "sql_timeout", "docker_ps_failed",
    "inspect_json_invalid", "shim_missing_fail_closed",
    "shim_invalid_fail_closed",
    "shim_wrong_resolution_fail_closed",
    "shim_type_mismatch_fail_closed",
    "chinese_space_user_profile_path",
    "alembic_0010_complete",
    "alembic_0010_missing_holdings_column",
    "alembic_0011_complete",
    "alembic_0011_missing_impacts_table",
    "alembic_0011_missing_column",
    "alembic_expected_narrowing_mismatch",
    "alembic_expected_unknown_rejected",
    "log_unique_rapid_concurrent")
  $scenarioNameMatches = [regex]::Matches($selfTest.StdOut,
    '(?m)^scenario=([a-z0-9_]+) ')
  $actualScenarioNames = @($scenarioNameMatches |
    ForEach-Object { $_.Groups[1].Value })
  Assert-Entry ($actualScenarioNames.Count -eq 34) `
    "selftest scenario lines exactly 34"
  Assert-Entry (@($actualScenarioNames |
    Select-Object -Unique).Count -eq 34) `
    "selftest scenario names unique 34"
  Assert-Entry ((@($actualScenarioNames | Sort-Object) `
      -join "`n") -eq
    (@($expectedScenarioNames | Sort-Object) -join "`n")) `
    "selftest scenario name set exactly locked 34"
  Assert-Entry (([regex]::Matches($selfTest.StdOut,
    '(?m)^scenario=[a-z0-9_]+ .* result=PASS\r?$')).Count `
    -eq 34) "selftest scenario result PASS lines exactly 34"
  Log-Line ("selftest_scenarios=" + $scenarioTotal +
    " selftest_passed=" + $scenarioPassed +
    " selftest_static_checks=" + $staticTotal +
    " selftest_scenario_names_locked=34")
  $preflight = Invoke-EntryChild "preflight" $powershellExe @(
    "-NoProfile", "-ExecutionPolicy", "Bypass",
    "-File", $dockerScript,
    "-ProjectDir", $ProjectDir,
    "-ExpectedGitSha", $ExpectedGitSha,
    "-ExpectedHead", $ExpectedHead,
    "-ExpectedScriptSha256", $ExpectedDockerScriptSha256,
    "-PreflightOnly") 900
  Assert-Entry (-not $preflight.TimedOut) `
    "preflight not timed out"
  Assert-Entry ($preflight.ExitCode -eq 0) `
    "preflight exit code 0"
  Assert-Entry ($preflight.StdErr.Trim() -eq "") `
    "preflight child stderr empty"
  Assert-Entry ((Count-Occurrences $preflight.StdOut `
    "D02BC02_DOCKER_POSTGRESQL_PREFLIGHT_PASS") -eq 1) `
    "exactly one preflight PASS marker"
  Assert-Entry ((Count-Occurrences $preflight.StdOut `
    "D02BC02_DOCKER_POSTGRESQL_PREFLIGHT_FAIL") -eq 0) `
    "no preflight FAIL marker"
  Assert-Entry ((Count-Occurrences $preflight.StdOut `
    "D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS") -eq 0) `
    "preflight did not claim full acceptance PASS"
  $manifestMatch = [regex]::Match($preflight.StdOut,
    "manifest_sha256=([0-9a-fA-F]{64})")
  Assert-Entry ($manifestMatch.Success) `
    "preflight manifest_sha256 reported"
  $manifestSha = $manifestMatch.Groups[1].Value.ToLowerInvariant()
  Log-Line ("preflight_manifest_sha256=" + $manifestSha)
  $logMatches = [regex]::Matches($preflight.StdOut,
    'log=([^\r\n]+)')
  Assert-Entry ($logMatches.Count -ge 1) `
    "preflight log path reported"
  $lastLogMatch = $logMatches[$logMatches.Count - 1]
  $preflightLog = $lastLogMatch.Groups[1].Value.Trim()
  Log-Line ("preflight_log=" + $preflightLog)
  Assert-Entry (Test-Path -LiteralPath $preflightLog) `
    "preflight log file exists"
  $preflightLogText = [System.IO.File]::ReadAllText($preflightLog)
  Assert-Entry ((Count-Occurrences $preflightLogText `
    "D02BC02_DOCKER_POSTGRESQL_PREFLIGHT_PASS") -eq 1) `
    "preflight log PASS marker exactly once"
  Assert-Entry ($preflightLogText.ToLowerInvariant().Contains(
    "manifest_sha256=" + $manifestSha)) `
    "preflight log manifest SHA256 matches child output"
  Log-Line "scope=selftest_and_preflight_only_not_full_246_not_business_db"
  return (Finish-Entry $true "all_w1_entry_gates_passed")
}
try {
  $entryExitCode = Invoke-W1AcceptanceEntry
  exit $entryExitCode
} catch {
  $failureMessage = [string]$_.Exception.Message
  try { Log-Line ("failure=" + $failureMessage) } catch { }
  $entryExitCode = Finish-Entry $false "w1_entry_gate_failed"
  exit $entryExitCode
}
