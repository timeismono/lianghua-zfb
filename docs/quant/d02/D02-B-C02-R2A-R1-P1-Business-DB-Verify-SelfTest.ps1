# D02-B-C02-R2a-R1-P2 + W1 PS5.1 regression harness for the
# business DB read-only verification script. Owner PC only: it
# shims a fake docker.cmd on PATH (canned inspect JSON, env
# values and psql rows), so NO real container, database or
# service is touched. Run:
#   powershell -NoProfile -ExecutionPolicy Bypass -File `
#     .\D02-B-C02-R2A-R1-P1-Business-DB-Verify-SelfTest.ps1
# Each dynamic scenario is executed and counted separately; the
# summary numbers come from actual execution, never hard-coded.
#
# W1 contract under test (owner-PC failure "'-U' is not
# recognized" came from PS5.1 legacy quoting + cmd.exe pipe
# re-parsing of an embedded-quote shell argument):
# - Before every scenario the harness proves, in a fresh child
#   PowerShell with the scenario PATH, that Get-Command docker
#   resolves FIRST to this shim and that the shim answers its
#   probe. Inside that same child the order is strict: resolve
#   the command, compare its full path and type against the
#   expected shim, and only on an exact match invoke the
#   verified full path. Missing, invalid, wrongly-resolved or
#   wrong-type docker fails closed and NO docker command is
#   invoked at all, so a real docker can never be reached by
#   accident. Guard scenarios prove the non-invocation with a
#   call-count record on the alternative command itself, never
#   by an empty exec record alone.
# - The guard probe is one here-string literal carried by
#   EncodedCommand (Base64 UTF-16LE), never an array of
#   code fragments joined with semicolons: the comma
#   operator binds tighter than string concatenation, so
#   fragment arrays flatten and corrupt the child script
#   (owner-PC parse failure at 6de923e).
# - The probe sets its console output encoding to UTF-8
#   as its very first statement, before any output, and
#   exits 7 with an explicit ASCII marker if that fails
#   or does not take effect (code page 65001). The parent
#   decodes the captured child bytes as UTF-8, so the
#   resolved shim path under a Chinese-plus-space work
#   root compares byte-for-byte instead of failing closed
#   on legacy-code-page mojibake on the success path.
# - The shim asserts the exact exec argv shape (printenv form
#   and psql form) and records every exec target, argv line,
#   user/db argument pair and the full stdin SQL. Batch
#   parameter delimiters in cmd.exe are space, tab, comma,
#   semicolon AND equals, so the unquoted psql argument
#   ON_ERROR_STOP=1 reaches this .cmd shim as TWO positional
#   parameters (ON_ERROR_STOP, then 1): 12 parameters, not
#   11. The shim checks both tokens at their real positions
#   (%~6, %~7) and shifts four times; %* still records the
#   original argv line with the equals sign intact, which
#   the harness verifies. Checking %~6 against the joined
#   form can never pass (owner-PC shim_bad_exec_argv at
#   aea1a494: first psql exec rejected before stdin read).
#   A rejected shape reports only a fixed reason token
#   (which check failed), never an argument value. The
#   harness verifies target, parameter values, exec count, SQL
#   completeness (read-only begin, timeout, rollback, pipes
#   and quotes intact as stdin data) and that no argv line
#   contains a pipe, quote, dollar sign or shell token.
# - Shim SQL classification uses disjoint unique markers
#   from the SQL output literals (identity 'IDENTITY|',
#   discovery information_schema.tables, counts
#   'DB_SIZE|'), never current_database: the count SQL
#   contains pg_database_size(current_database()), so
#   the old first-match on current_database returned
#   identity.txt for the count query (owner-PC aebc7b3:
#   scenarios=27 passed=17 failed=10 static_checks=51,
#   every count-reaching scenario VERSION_MISMATCH).
#   Exactly one marker must match; zero or multiple
#   markers fail closed (exit 8, fixed token). The shim
#   records sql_class/return_file per psql call before
#   the stderr/hang/fail branches, and the harness
#   verifies the class sequence plus each complete SQL
#   block (read-only begin, statement_timeout, rollback,
#   exactly one marker; the count block still contains
#   current_database() and must classify as count).
# - Returned-row assertions are per declared SQL outcome,
#   never inferred from psql call count alone: a submitted
#   identity SQL that fails or times out returns no
#   IDENTITY row (owner-PC 4e61e348: scenarios=27
#   passed=25 failed=2, sql_query_failed and sql_timeout
#   each only identity_row_count=0 expected=1, while
#   status/exit/markers were already correct). Every
#   Run-Scenario call declares SqlOutcome explicitly:
#   no_sql, identity_returned, all_sql_returned,
#   identity_sql_failed or identity_sql_timeout. Success
#   requires exactly one exact IDENTITY row (plus
#   discover/count rows when all SQL returned); failure
#   and timeout require zero IDENTITY/discover/count
#   rows, their own failure/timeout markers, nonzero
#   exit, QUERY_FAILED and no VERIFIED_READONLY, and
#   timeout elapsed bounded. Submitted-SQL assertions
#   (stdin blocks, class sequence, read-only begin,
#   statement_timeout, ROLLBACK) still apply to failed
#   and timed-out calls: submission is not return.
# - Child stdout/stderr/exit code are captured separately via
#   ProcessStartInfo: stderr can never become a terminating
#   NativeCommandError in this harness, and the main script
#   must log docker stderr itself while deciding by exit code.
# - The work root itself contains Chinese characters and a
#   space, so the shim path, project paths and log paths all
#   exercise the owner-profile path shape in every scenario.
# Alembic allow-set contract: default rows stay at the
# legacy 0009 base contract; dedicated scenarios prove
# 0010/0011 complete cumulative schema VERIFIED, 0010
# missing a holdings column, 0011 missing the impacts
# table and 0011 missing a news column SCHEMA_MISMATCH,
# and unknown 9999 VERSION_MISMATCH (retained). A version
# string alone never verifies.
# Owner-PC 8d24f7e: scenarios=34 passed=31 failed=3
# static_checks=52, entry exit 1. The three failures were
# exactly the missing-table/column scenarios: expected and
# actual SCHEMA_MISMATCH exit 2, but discover_row_missing /
# expected_substring_missing. Root cause is harness row
# construction, not the main script: Get-DiscoverRows0010/
# 0011 return with the comma operator (return ,$rows) so
# assignment and argument passing keep the row array, but
# piping the call directly into Where-Object delivers the
# whole array as ONE pipeline object, so the filter never
# sees individual rows. The single-equality filters passed
# the unfiltered array through as one nested element
# (discover.txt became one space-joined garbled line) and
# the impacts filter (equality plus StartsWith) rejected
# the array outright (discover.txt empty). Either way the
# main script's earlier missing_required_tables check
# finished SCHEMA_MISMATCH exit 2 before the version
# contract, masking the intended defect: status/exit were
# coincidentally right, the specific missing table/column
# reason never printed. Fix: assign first, then filter the
# variable (pipeline enumerates its elements), and assert
# the full specific reason including the alembic version,
# so each scenario proves it failed for the designated
# defect, never an earlier schema check. The generic
# all_sql_returned discover/count row protection is
# unchanged and still applies to all three.
# Simulated JSON is UTF-8 without BOM, as real docker inspect
# emits. ASCII only in this file.
param(
  [string]$MainScript = (Join-Path $PSScriptRoot `
    "D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1")
)
$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$CnName = ([string][char]0x66F9 + [string][char]0x5929 +
  [string][char]0x8D6B)
$Stamp = Get-Date -Format "yyyyMMddHHmmss"
$Rand = Get-Random -Minimum 100000 -Maximum 999999
$WorkRoot = Join-Path $env:TEMP ("lianghua dbverify " + $CnName +
  " selftest-" + $Stamp + "-" + $Rand)
$ShimDir = Join-Path $WorkRoot "shim"
New-Item -ItemType Directory -Force -Path $ShimDir | Out-Null
$ShimPath = Join-Path $ShimDir "docker.cmd"
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
Write-Host ("powershell_version=" +
  $PSVersionTable.PSVersion.ToString())
Write-Host ("work_root=" + $WorkRoot)
if (-not (Test-Path -LiteralPath $MainScript)) {
  Write-Host "SELFTEST_RESULT=FAIL reason=main_script_not_found"
  exit 1
}

$shimLines = @(
  "@echo off",
  "rem LIANGHUA_DOCKER_SHIM_W1",
  "if `"%~1`"==`"__shim_probe__`" goto dprobe",
  "echo %*>>`"%SHIM_DIR%\docker_calls_all.txt`"",
  "if `"%~1`"==`"ps`" goto dps",
  "if `"%~1`"==`"inspect`" goto dins",
  "if `"%~1`"==`"exec`" goto dexec",
  "echo shim_unknown_command %~1 1>&2",
  "exit /b 9",
  ":dprobe",
  "echo probe>>`"%SHIM_DIR%\probe_calls_all.txt`"",
  "echo SHIM_PROBE_OK",
  "exit /b 0",
  ":dps",
  "if `"%SHIM_FAIL_PS%`"==`"1`" goto dpsfail",
  "for %%i in (%SHIM_ID_LIST%) do echo %%i",
  "exit /b 0",
  ":dpsfail",
  "echo shim_ps_failure_stderr 1>&2",
  "exit /b 1",
  ":dins",
  "type `"%SHIM_DIR%\inspect-%~2.json`"",
  "if errorlevel 1 exit /b 1",
  "exit /b 0",
  ":dexec",
  "set `"SHIM_BAD_REASON=exec_shape`"",
  "echo %*>>`"%SHIM_DIR%\exec_args_all.txt`"",
  "if `"%~2`"==`"-i`" goto dexecpsql",
  "echo %~2>>`"%SHIM_DIR%\exec_targets_all.txt`"",
  "if not `"%~3`"==`"printenv`" goto dbadargv",
  "if `"%~4`"==`"POSTGRES_USER`" goto denvuser",
  "if `"%~4`"==`"POSTGRES_DB`" goto denvdb",
  "goto dbadargv",
  ":denvuser",
  "type `"%SHIM_DIR%\env_user.txt`"",
  "exit /b 0",
  ":denvdb",
  "type `"%SHIM_DIR%\env_db.txt`"",
  "exit /b 0",
  ":dexecpsql",
  "rem cmd batch delimiters include equals: the psql",
  "rem variable assignment arrives as two parameters,",
  "rem ON_ERROR_STOP then 1, so positions are exec=1",
  "rem -i=2 container=3 psql=4 -v=5 name=6 value=7",
  "rem -At=8 -U=9 user=10 -d=11 db=12, four shifts.",
  "echo %~3>>`"%SHIM_DIR%\exec_targets_all.txt`"",
  "set `"SHIM_BAD_REASON=psql_token`"",
  "if not `"%~4`"==`"psql`" goto dbadargv",
  "set `"SHIM_BAD_REASON=psql_v_flag`"",
  "if not `"%~5`"==`"-v`" goto dbadargv",
  "set `"SHIM_BAD_REASON=psql_on_error_stop_name`"",
  "if not `"%~6`"==`"ON_ERROR_STOP`" goto dbadargv",
  "set `"SHIM_BAD_REASON=psql_on_error_stop_value`"",
  "if not `"%~7`"==`"1`" goto dbadargv",
  "set `"SHIM_BAD_REASON=psql_at_flag`"",
  "if not `"%~8`"==`"-At`" goto dbadargv",
  "set `"SHIM_BAD_REASON=psql_u_flag`"",
  "if not `"%~9`"==`"-U`" goto dbadargv",
  "shift",
  "set `"SHIM_EXEC_USER=%~9`"",
  "set `"SHIM_BAD_REASON=psql_user_missing`"",
  "if `"%~9`"==`"`" goto dbadargv",
  "shift",
  "set `"SHIM_BAD_REASON=psql_d_flag`"",
  "if not `"%~9`"==`"-d`" goto dbadargv",
  "shift",
  "set `"SHIM_EXEC_DB=%~9`"",
  "set `"SHIM_BAD_REASON=psql_db_missing`"",
  "if `"%~9`"==`"`" goto dbadargv",
  "shift",
  "set `"SHIM_BAD_REASON=psql_extra_arg`"",
  "if not `"%~9`"==`"`" goto dbadargv",
  "echo %SHIM_EXEC_USER%^|%SHIM_EXEC_DB%>>`"%SHIM_DIR%\exec_env_args_all.txt`"",
  "findstr /R `"^`" > `"%SHIM_DIR%\stdin.txt`"",
  "type `"%SHIM_DIR%\stdin.txt`" >> `"%SHIM_DIR%\stdin_all.txt`"",
  "echo ---SQL-END--->>`"%SHIM_DIR%\stdin_all.txt`"",
  "rem SQL kind by disjoint unique markers only, never",
  "rem current_database: count SQL contains it inside",
  "rem pg_database_size(current_database()). Exactly one",
  "rem marker must match; zero/multiple fail closed.",
  "set `"SHIM_SQL_CLASS=unknown`"",
  "set `"SHIM_SQL_RETURN=none`"",
  "findstr /C:`"'DB_SIZE|'`" `"%SHIM_DIR%\stdin.txt`" >nul",
  "if errorlevel 1 goto dsqlidentcheck",
  "set `"SHIM_SQL_CLASS=count`"",
  "set `"SHIM_SQL_RETURN=count.txt`"",
  ":dsqlidentcheck",
  "findstr /C:`"'IDENTITY|'`" `"%SHIM_DIR%\stdin.txt`" >nul",
  "if errorlevel 1 goto dsqldisccheck",
  "if not `"%SHIM_SQL_CLASS%`"==`"unknown`" goto dsqlambiguous",
  "set `"SHIM_SQL_CLASS=identity`"",
  "set `"SHIM_SQL_RETURN=identity.txt`"",
  ":dsqldisccheck",
  "findstr /C:`"information_schema.tables`" `"%SHIM_DIR%\stdin.txt`" >nul",
  "if errorlevel 1 goto dsqlclassdone",
  "if not `"%SHIM_SQL_CLASS%`"==`"unknown`" goto dsqlambiguous",
  "set `"SHIM_SQL_CLASS=discover`"",
  "set `"SHIM_SQL_RETURN=discover.txt`"",
  ":dsqlclassdone",
  "if `"%SHIM_SQL_CLASS%`"==`"unknown`" goto dsqlunknown",
  "echo sql_class=%SHIM_SQL_CLASS% return_file=%SHIM_SQL_RETURN%>>`"%SHIM_DIR%\sql_class_all.txt`"",
  "if `"%SHIM_STDERR_SQL%`"==`"1`" echo shim_sql_stderr_marker 1>&2",
  "if `"%SHIM_HANG_SQL%`"==`"1`" goto dhang",
  "if `"%SHIM_FAIL_SQL%`"==`"1`" goto dfailsql",
  "type `"%SHIM_DIR%\%SHIM_SQL_RETURN%`"",
  "exit /b 0",
  ":dhang",
  "ping -n 31 127.0.0.1 >nul",
  "exit /b 0",
  ":dfailsql",
  "echo shim_sql_failure_stderr 1>&2",
  "exit /b 1",
  ":dsqlunknown",
  "echo sql_class=unknown return_file=none>>`"%SHIM_DIR%\sql_class_all.txt`"",
  "echo shim_sql_class_unknown 1>&2",
  "exit /b 8",
  ":dsqlambiguous",
  "echo sql_class=ambiguous return_file=none>>`"%SHIM_DIR%\sql_class_all.txt`"",
  "echo shim_sql_class_ambiguous 1>&2",
  "exit /b 8",
  ":dbadargv",
  "rem Fixed reason token only, never an argument value:",
  "rem this shim exists only in synthetic SelfTest runs.",
  "echo shim_bad_exec_argv reason=%SHIM_BAD_REASON% 1>&2",
  "exit /b 8"
)
[System.IO.File]::WriteAllText(
  $ShimPath,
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
  $env:SHIM_STDERR_SQL = "0"
  $env:SHIM_HANG_SQL = "0"
  $env:SHIM_FAIL_PS = "0"
  Write-Rows "env_user.txt" @("pfm")
  Write-Rows "env_db.txt" @("private_fund_manager")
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
function Get-Holdings0010ColumnRows {
  return ,@(
    "COLUMN|quant2_fund_holdings|raw_security_code",
    "COLUMN|quant2_fund_holdings|market",
    "COLUMN|quant2_fund_holdings|exchange",
    "COLUMN|quant2_fund_holdings|security_id")
}
function Get-DiscoverRows0010 {
  $rows = @(
    "TABLE|alembic_version", "TABLE|quant2_fund_holdings",
    "TABLE|quant2_fund_nav", "TABLE|quant2_funds",
    "TABLE|quant2_news_entity_links", "TABLE|quant2_news_items",
    "COLUMN|quant2_funds|code", "COLUMN|quant2_funds|name")
  $rows = $rows + (Get-Holdings0010ColumnRows)
  return ,$rows
}
function Get-DiscoverRows0011 {
  $rows = Get-DiscoverRows0010
  $rows = $rows + @(
    "TABLE|quant2_news_events",
    "TABLE|quant2_news_fetch_runs",
    "TABLE|quant2_news_fund_impacts",
    "COLUMN|quant2_news_items|available_at_basis",
    "COLUMN|quant2_news_items|ingestion_mode",
    "COLUMN|quant2_news_fetch_runs|retry_count",
    "COLUMN|quant2_news_fetch_runs|failure_reason",
    "COLUMN|quant2_news_events|direction",
    "COLUMN|quant2_news_events|intensity",
    "COLUMN|quant2_news_fund_impacts|id",
    "COLUMN|quant2_news_fund_impacts|news_id",
    "COLUMN|quant2_news_fund_impacts|fund_code",
    "COLUMN|quant2_news_fund_impacts|security_id",
    "COLUMN|quant2_news_fund_impacts|industry",
    "COLUMN|quant2_news_fund_impacts|direction",
    "COLUMN|quant2_news_fund_impacts|impact_score",
    "COLUMN|quant2_news_fund_impacts|confidence",
    "COLUMN|quant2_news_fund_impacts|signal_eligible",
    "COLUMN|quant2_news_fund_impacts|components",
    "COLUMN|quant2_news_fund_impacts|signal_created_at",
    "COLUMN|quant2_news_fund_impacts|available_at",
    "COLUMN|quant2_news_fund_impacts|available_at_basis",
    "COLUMN|quant2_news_fund_impacts|execution_date",
    "COLUMN|quant2_news_fund_impacts|confirm_date",
    "COLUMN|quant2_news_fund_impacts|calendar_basis",
    "COLUMN|quant2_news_fund_impacts|model_name",
    "COLUMN|quant2_news_fund_impacts|model_version",
    "COLUMN|quant2_news_fund_impacts|created_at")
  return ,$rows
}
function Write-CountRows($AlembicVersion) {
  Write-Rows "count.txt" @(
    "DB_SIZE|10 MB", ("ALEMBIC|" + $AlembicVersion),
    "COUNT|quant2_funds|30915", "COUNT|quant2_fund_nav|0",
    "COUNT|quant2_fund_holdings|268", "COUNT|quant2_news_items|40",
    "COUNT|quant2_news_entity_links|97",
    "COUNT|quant2_news_fund_impacts|0",
    "FUNDS_DETAIL|distinct_code=30915|missing_name=0")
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
function Start-ChildProcess {
  param(
    [string]$FilePath,
    [string[]]$Arguments
  )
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
  [void]$proc.Start()
  $outStream = New-Object System.IO.MemoryStream
  $errStream = New-Object System.IO.MemoryStream
  $outTask = $proc.StandardOutput.BaseStream.CopyToAsync($outStream)
  $errTask = $proc.StandardError.BaseStream.CopyToAsync($errStream)
  try { $proc.StandardInput.Close() } catch { }
  return [pscustomobject]@{
    Proc = $proc; OutStream = $outStream; ErrStream = $errStream
    OutTask = $outTask; ErrTask = $errTask }
}
function Wait-ChildProcess {
  param(
    $Handle,
    [int]$TimeoutSec = 180
  )
  $proc = $Handle.Proc
  $timedOut = $false
  if (-not $proc.WaitForExit($TimeoutSec * 1000)) {
    $timedOut = $true
    try { $proc.Kill() } catch { }
    try { [void]$proc.WaitForExit(5000) } catch { }
  }
  try {
    [void][System.Threading.Tasks.Task]::WaitAll(
      @($Handle.OutTask, $Handle.ErrTask), 5000)
  } catch { }
  $exitCode = -1
  try { $exitCode = $proc.ExitCode } catch { $exitCode = -1 }
  if ($timedOut) { $exitCode = -1 }
  # Parent side of the encoding pair: child bytes are
  # decoded as UTF-8 exactly. Every child that can print
  # a Chinese-plus-space path sets its console output
  # encoding to UTF-8 before its first output (the guard
  # probe below, the main script and this harness).
  $utf8 = [System.Text.Encoding]::UTF8
  $result = [pscustomobject]@{
    ExitCode = $exitCode; TimedOut = $timedOut
    StdOut = $utf8.GetString($Handle.OutStream.ToArray())
    StdErr = $utf8.GetString($Handle.ErrStream.ToArray()) }
  $Handle.OutStream.Dispose(); $Handle.ErrStream.Dispose()
  $proc.Dispose()
  return $result
}
function Invoke-ChildProcess {
  param(
    [string]$FilePath,
    [string[]]$Arguments,
    [int]$TimeoutSec = 180
  )
  $handle = Start-ChildProcess $FilePath $Arguments
  return (Wait-ChildProcess $handle $TimeoutSec)
}
function Assert-ShimHit($ExpectedShimPath) {
  if (-not (Test-Path -LiteralPath $ExpectedShimPath)) {
    throw ("shim_missing path=" + $ExpectedShimPath)
  }
  $shimText = [System.IO.File]::ReadAllText($ExpectedShimPath)
  if (-not $shimText.Contains("LIANGHUA_DOCKER_SHIM_W1")) {
    throw "shim_invalid marker_missing"
  }
  # The expected path travels via the environment, never as a
  # quoted command-line argument (Chinese + space path shape).
  # Inside the SAME child PowerShell, in strict order:
  #   1. resolve docker (all command types, precedence order)
  #   2. compare command type, extension and full path with
  #      the expected shim
  #   3. only on exact match, invoke the verified full path
  # Missing, type-mismatched or path-mismatched resolution
  # exits before any docker invocation.
  # The probe is ONE here-string literal, never an array of
  # fragments joined later. Owner-PC failure at 6de923e: the
  # fragment array mixed commas with string concatenation,
  # and in PowerShell the comma operator binds TIGHTER than
  # '+', so every fragment became its own array element and
  # the semicolon join inserted a semicolon inside method
  # calls and other expressions, so the child failed to
  # parse before resolving anything. The
  # here-string also keeps resolve/compare/invoke order
  # readable exactly as the child executes it.
  # Transport is EncodedCommand (Base64 of UTF-16LE, as
  # powershell.exe requires): the encoded text has no
  # spaces, quotes or semicolons, so ProcessStartInfo
  # argument quoting cannot re-split or re-parse the code.
  # Encoding pair: the probe's first statement sets the
  # child console output encoding to UTF-8 and verifies
  # code page 65001 before printing the resolved path;
  # any failure exits 7 with an explicit ASCII marker and
  # invokes nothing. The parent decodes UTF-8 (above), so
  # a Chinese-plus-space shim path survives the pipe.
  $probeScript = @'
try {
  [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
  if ([Console]::OutputEncoding.CodePage -ne 65001) {
    throw 'output_encoding_not_utf8' }
} catch {
  try { [Console]::WriteLine(
    'shim_probe_output_encoding_utf8_failed') } catch { }
  exit 7
}
$expectedPath = [string]$env:SHIM_EXPECTED_DOCKER_PATH
if (-not $expectedPath) {
  Write-Output 'shim_expected_path_missing'; exit 6 }
$found = @(Get-Command docker -All -ErrorAction SilentlyContinue)
if ($found.Count -eq 0) {
  Write-Output 'shim_resolution_missing'; exit 3 }
$first = $found[0]
$resolved = [string]$first.Source
if (-not $resolved) { $resolved = [string]$first.Path }
Write-Output $resolved
if ([string]$first.CommandType -ne 'Application') {
  Write-Output ('shim_type_mismatch type=' +
    [string]$first.CommandType); exit 5 }
$expectedExt = [System.IO.Path]::GetExtension($expectedPath).ToLowerInvariant()
$resolvedExt = [System.IO.Path]::GetExtension($resolved).ToLowerInvariant()
if ($resolvedExt -ne $expectedExt) {
  Write-Output ('shim_type_mismatch ext=' + $resolvedExt); exit 5 }
if ($resolved -ine $expectedPath) {
  Write-Output 'shim_resolution_mismatch'; exit 4 }
& $expectedPath '__shim_probe__'
exit $LASTEXITCODE
'@
  $probeEncoded = [System.Convert]::ToBase64String(
    [System.Text.Encoding]::Unicode.GetBytes($probeScript))
  $powershellExe = Join-Path $PSHOME "powershell.exe"
  $savedExpected = $env:SHIM_EXPECTED_DOCKER_PATH
  $env:SHIM_EXPECTED_DOCKER_PATH = $ExpectedShimPath
  try {
    $probe = Invoke-ChildProcess $powershellExe @(
      "-NoProfile", "-ExecutionPolicy", "Bypass",
      "-EncodedCommand", $probeEncoded) 30
  } finally {
    if ($null -eq $savedExpected) {
      Remove-Item Env:SHIM_EXPECTED_DOCKER_PATH `
        -ErrorAction SilentlyContinue
    } else {
      $env:SHIM_EXPECTED_DOCKER_PATH = $savedExpected
    }
  }
  if ($probe.ExitCode -eq 7) {
    $probeOut7 = ($probe.StdOut -replace "`r?`n", " ").Trim()
    throw ("shim_probe_output_encoding_utf8_failed exit=7" +
      " output=" + $probeOut7 +
      " stderr=" + $probe.StdErr.Trim() +
      " expected=" + $ExpectedShimPath)
  }
  if ($probe.ExitCode -ne 0) {
    $probeOut = ($probe.StdOut -replace "`r?`n", " ").Trim()
    throw ("shim_guard_child_failed exit=" + $probe.ExitCode +
      " output=" + $probeOut +
      " stderr=" + $probe.StdErr.Trim() +
      " expected=" + $ExpectedShimPath)
  }
  $probeLines = @($probe.StdOut -split "`r?`n" |
    Where-Object { $_.Trim() -ne "" })
  if ($probeLines.Count -lt 2) {
    throw "shim_probe_output_incomplete"
  }
  $resolved = $probeLines[0].Trim()
  if ($resolved -ine $ExpectedShimPath) {
    throw ("shim_resolution_mismatch resolved=" + $resolved +
      " expected=" + $ExpectedShimPath)
  }
  if ($probeLines[1].Trim() -ne "SHIM_PROBE_OK") {
    throw "shim_probe_marker_missing"
  }
  return $true
}
function Reset-RecordFiles {
  foreach ($f in @("docker_calls_all.txt", "exec_target.txt",
                   "exec_targets_all.txt", "exec_args_all.txt",
                   "exec_env_args_all.txt", "stdin.txt",
                   "stdin_all.txt", "sql_class_all.txt",
                   "probe_calls_all.txt",
                   "wrong_docker_calls.txt",
                   "type_docker_calls.txt",
                   "invalid_docker_calls.txt")) {
    $fp = Join-Path $ShimDir $f
    if (Test-Path -LiteralPath $fp) {
      Remove-Item -LiteralPath $fp -Force
    }
  }
}
function Read-RecordLines($FileName) {
  $fp = Join-Path $ShimDir $FileName
  if (-not (Test-Path -LiteralPath $fp)) { return ,@() }
  $lines = @()
  foreach ($line in [System.IO.File]::ReadAllLines($fp)) {
    if ($line.Trim() -ne "") { $lines += $line.Trim() }
  }
  return ,$lines
}
function Count-Occurrences($Text, $Needle) {
  if (-not $Text) { return 0 }
  return ([regex]::Matches($Text, [regex]::Escape($Needle))).Count
}
function Get-SqlOutcomeReasons {
  # Pure returned-row contract, executed by Run-Scenario
  # on real child stdout and by the static checks on
  # synthetic positive/negative examples. The outcome is
  # declared per scenario; an empty or unknown outcome
  # fails closed. Returned rows are distinguished from
  # submitted SQL: stdin/class assertions live in
  # Run-Scenario and apply even when the call fails.
  param(
    [string]$Outcome,
    [string]$StdoutText,
    [string]$ExpectedStatus,
    [int]$ExitCode,
    [int]$PsqlCount,
    [string]$ExpectedIdentityRow,
    [double]$ElapsedSec
  )
  $reasons = @()
  if ($null -eq $StdoutText) { $StdoutText = "" }
  $identityCount = Count-Occurrences $StdoutText "IDENTITY|"
  $tableCount = Count-Occurrences $StdoutText "TABLE|"
  $dbSizeCount = Count-Occurrences $StdoutText "DB_SIZE|"
  $alembicCount = Count-Occurrences $StdoutText "ALEMBIC|"
  $countRowCount = Count-Occurrences $StdoutText "COUNT|"
  $verifiedCount = Count-Occurrences $StdoutText `
    "VERIFIED_READONLY"
  if ($ExpectedStatus -eq "VERIFIED_READONLY") {
    if ($verifiedCount -ne 1) {
      $reasons += ("verified_row_count=" + $verifiedCount +
        " expected=1")
    }
  } elseif ($verifiedCount -ne 0) {
    $reasons += ("verified_present_on_failure count=" +
      $verifiedCount)
  }
  $downstreamCount = $tableCount + $dbSizeCount +
    $alembicCount + $countRowCount
  switch ($Outcome) {
    "no_sql" {
      if ($PsqlCount -ne 0) {
        $reasons += ("psql_count=" + $PsqlCount +
          " expected=0 outcome=no_sql")
      }
      if ($ExpectedIdentityRow -ne "") {
        $reasons += "identity_row_declared_but_no_sql"
      }
      if ($identityCount -ne 0) {
        $reasons += ("identity_row_count=" + $identityCount +
          " expected=0 outcome=no_sql")
      }
      if ($downstreamCount -ne 0) {
        $reasons += ("downstream_row_count=" +
          $downstreamCount + " expected=0 outcome=no_sql")
      }
      break
    }
    "identity_returned" {
      if ($PsqlCount -ne 1) {
        $reasons += ("psql_count=" + $PsqlCount +
          " expected=1 outcome=identity_returned")
      }
      if (-not $ExpectedIdentityRow) {
        $reasons += "identity_row_not_declared"
      } elseif ($identityCount -ne 1) {
        $reasons += ("identity_row_count=" + $identityCount +
          " expected=1 outcome=identity_returned")
      } elseif (-not $StdoutText.Contains(
          $ExpectedIdentityRow)) {
        $reasons += ("identity_row_mismatch expected=" +
          $ExpectedIdentityRow)
      }
      if ($downstreamCount -ne 0) {
        $reasons += ("downstream_row_count=" +
          $downstreamCount +
          " expected=0 outcome=identity_returned")
      }
      if ($ExpectedStatus -eq "VERIFIED_READONLY") {
        $reasons += "identity_only_cannot_be_verified"
      }
      break
    }
    "all_sql_returned" {
      if ($PsqlCount -ne 3) {
        $reasons += ("psql_count=" + $PsqlCount +
          " expected=3 outcome=all_sql_returned")
      }
      if (-not $ExpectedIdentityRow) {
        $reasons += "identity_row_not_declared"
      } elseif ($identityCount -ne 1) {
        $reasons += ("identity_row_count=" + $identityCount +
          " expected=1 outcome=all_sql_returned")
      } elseif (-not $StdoutText.Contains(
          $ExpectedIdentityRow)) {
        $reasons += ("identity_row_mismatch expected=" +
          $ExpectedIdentityRow)
      }
      if ($tableCount -lt 1) {
        $reasons += "discover_row_missing"
      }
      if ($dbSizeCount -ne 1) {
        $reasons += "count_row_db_size_not_one"
      }
      if ($alembicCount -ne 1) {
        $reasons += "count_row_alembic_not_one"
      }
      if ($countRowCount -lt 1) {
        $reasons += "count_row_count_missing"
      }
      break
    }
    "identity_sql_failed" {
      if ($PsqlCount -ne 1) {
        $reasons += ("psql_count=" + $PsqlCount +
          " expected=1 outcome=identity_sql_failed")
      }
      if ($ExpectedIdentityRow -ne "") {
        $reasons += "identity_row_declared_but_sql_failed"
      }
      if ($identityCount -ne 0) {
        $reasons += ("identity_row_present_on_sql_failure" +
          " count=" + $identityCount)
      }
      if ($downstreamCount -ne 0) {
        $reasons += ("downstream_row_count=" +
          $downstreamCount +
          " expected=0 outcome=identity_sql_failed")
      }
      if ($ExpectedStatus -ne "QUERY_FAILED") {
        $reasons += ("sql_failure_status_not_query_failed" +
          " expected=" + $ExpectedStatus)
      }
      if ($ExitCode -eq 0) {
        $reasons += "sql_failure_exit_zero"
      }
      if (-not $StdoutText.Contains(
          "shim_sql_failure_stderr")) {
        $reasons += "sql_failure_stderr_marker_missing"
      }
      if (-not $StdoutText.Contains(
          "docker_exit step=psql exit_code=1")) {
        $reasons += "sql_failure_docker_exit_missing"
      }
      if (-not $StdoutText.Contains(
          "reason=identity_query_failed")) {
        $reasons += "sql_failure_reason_missing"
      }
      if ($StdoutText.Contains("docker_timeout")) {
        $reasons += "sql_failure_timeout_marker_present"
      }
      break
    }
    "identity_sql_timeout" {
      if ($PsqlCount -ne 1) {
        $reasons += ("psql_count=" + $PsqlCount +
          " expected=1 outcome=identity_sql_timeout")
      }
      if ($ExpectedIdentityRow -ne "") {
        $reasons += "identity_row_declared_but_sql_timeout"
      }
      if ($identityCount -ne 0) {
        $reasons += ("identity_row_present_on_sql_timeout" +
          " count=" + $identityCount)
      }
      if ($downstreamCount -ne 0) {
        $reasons += ("downstream_row_count=" +
          $downstreamCount +
          " expected=0 outcome=identity_sql_timeout")
      }
      if ($ExpectedStatus -ne "QUERY_FAILED") {
        $reasons += ("sql_timeout_status_not_query_failed" +
          " expected=" + $ExpectedStatus)
      }
      if ($ExitCode -eq 0) {
        $reasons += "sql_timeout_exit_zero"
      }
      if (-not $StdoutText.Contains(
          "docker_timeout step=psql timeout_sec=5")) {
        $reasons += "sql_timeout_marker_missing"
      }
      if (-not $StdoutText.Contains(
          "reason=identity_query_failed")) {
        $reasons += "sql_timeout_reason_missing"
      }
      if ($StdoutText.Contains("shim_sql_failure_stderr")) {
        $reasons += "sql_timeout_failure_marker_present"
      }
      # Bounded: the main script is given a 5s docker
      # timeout against a ~30s shim hang. Elapsed must
      # prove the wait happened (>=4s) and that the
      # hang was cut off, not awaited (<25s).
      if ($ElapsedSec -lt 4 -or $ElapsedSec -ge 25) {
        $reasons += ("sql_timeout_elapsed_out_of_bounds" +
          " elapsed_sec=" +
          [math]::Round($ElapsedSec, 1))
      }
      break
    }
    default {
      $reasons += ("unknown_sql_outcome outcome=" + $Outcome)
    }
  }
  return ,$reasons
}

$script:ScenarioCount = 0
$script:PassCount = 0
$script:FailCount = 0
# SqlOutcome is the declared returned-row outcome (see
# Get-SqlOutcomeReasons); empty fails closed, so every
# call site states it explicitly. ExpectedIdentityRow
# defaults to the correct read-back; mismatch scenarios
# override it with the exact returned row, and
# no_sql/failure/timeout pass "".
function Run-Scenario {
  param(
    [string]$ScenarioName,
    [string]$ProjectDirPath,
    [string]$ExpectedStatus,
    [int]$ExpectedExit,
    [string]$ExpectedContainer,
    [int]$ExpectedExecCount,
    [string]$ExpectedSubstring = "",
    [string]$ExpectedExecUser = "pfm",
    [string]$ExpectedExecDb = "private_fund_manager",
    [string[]]$ExtraMainArgs = @(),
    [string]$SqlOutcome = "",
    [string]$ExpectedIdentityRow =
      "IDENTITY|private_fund_manager|pfm"
  )
  $script:ScenarioCount += 1
  Reset-RecordFiles
  $env:SHIM_DIR = $ShimDir
  $savedPath = $env:PATH
  $env:PATH = $ShimDir + ";" + $savedPath
  $reasons = @()
  $child = $null
  $elapsedSec = 0.0
  try {
    try {
      [void](Assert-ShimHit $ShimPath)
    } catch {
      $reasons += ("shim_guard_failed: " + $_.Exception.Message)
    }
    if ($reasons.Count -eq 0) {
      $powershellExe = Join-Path $PSHOME "powershell.exe"
      $childArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", $MainScript, "-ProjectDir", $ProjectDirPath) +
        $ExtraMainArgs
      $stopwatch = [System.Diagnostics.Stopwatch]::StartNew()
      $child = Invoke-ChildProcess $powershellExe $childArgs 180
      $stopwatch.Stop()
      $elapsedSec = $stopwatch.Elapsed.TotalSeconds
    }
  } finally { $env:PATH = $savedPath }
  $stdout = ""; $stderr = ""; $exitCode = -99
  if ($null -ne $child) {
    $stdout = $child.StdOut; $stderr = $child.StdErr
    $exitCode = $child.ExitCode
    if ($child.TimedOut) { $reasons += "child_timed_out" }
  }
  $statusCount = Count-Occurrences $stdout `
    "BUSINESS_DB_AUDIT_STATUS="
  $actualStatus = "NONE"
  $statusMatch = [regex]::Match($stdout,
    "BUSINESS_DB_AUDIT_STATUS=([A-Z_]+)")
  if ($statusMatch.Success) {
    $actualStatus = $statusMatch.Groups[1].Value
  }
  if ($statusCount -ne 1) {
    $reasons += ("status_line_count=" + $statusCount)
  }
  if ($actualStatus -ne $ExpectedStatus) {
    $reasons += ("status_mismatch actual=" + $actualStatus)
  }
  if ($exitCode -ne $ExpectedExit) {
    $reasons += ("exit_mismatch actual=" + $exitCode)
  }
  if ($stderr.Trim() -ne "") {
    $reasons += "child_stderr_not_empty"
  }
  $targets = Read-RecordLines "exec_targets_all.txt"
  $execArgs = Read-RecordLines "exec_args_all.txt"
  $envArgs = Read-RecordLines "exec_env_args_all.txt"
  $stdinAll = ""
  $stdinPath = Join-Path $ShimDir "stdin_all.txt"
  if (Test-Path -LiteralPath $stdinPath) {
    $stdinAll = [System.IO.File]::ReadAllText($stdinPath)
  }
  $selectedContainer = "none"
  if ($targets.Count -gt 0) {
    $selectedContainer = ($targets | Select-Object -Unique) `
      -join ","
  }
  $expectedSelected = $ExpectedContainer
  if (-not $expectedSelected) { $expectedSelected = "none" }
  if ($selectedContainer -ne $expectedSelected) {
    $reasons += ("container_mismatch actual=" + $selectedContainer)
  }
  if ($targets.Count -ne $ExpectedExecCount) {
    $reasons += ("exec_target_count=" + $targets.Count +
      " expected=" + $ExpectedExecCount)
  }
  if ($execArgs.Count -ne $ExpectedExecCount) {
    $reasons += ("exec_args_count=" + $execArgs.Count +
      " expected=" + $ExpectedExecCount)
  }
  $psqlCount = 0
  foreach ($argLine in $execArgs) {
    if ($argLine.Contains("|") -or $argLine.Contains('"') -or
        $argLine.Contains('$') -or $argLine.Contains(" sh ")) {
      $reasons += ("exec_argv_not_safe: " + $argLine)
    }
    $wantPsql = "exec -i " + $ExpectedContainer +
      " psql -v ON_ERROR_STOP=1 -At -U " + $ExpectedExecUser +
      " -d " + $ExpectedExecDb
    $wantUser = "exec " + $ExpectedContainer +
      " printenv POSTGRES_USER"
    $wantDb = "exec " + $ExpectedContainer +
      " printenv POSTGRES_DB"
    if ($argLine -eq $wantPsql) { $psqlCount += 1 }
    elseif ($argLine -ne $wantUser -and $argLine -ne $wantDb) {
      $reasons += ("exec_argv_unexpected: " + $argLine)
    }
  }
  if ($envArgs.Count -ne $psqlCount) {
    $reasons += ("exec_env_args_count=" + $envArgs.Count +
      " psql_count=" + $psqlCount)
  }
  foreach ($envArg in $envArgs) {
    if ($envArg -ne ($ExpectedExecUser + "|" + $ExpectedExecDb)) {
      $reasons += ("exec_env_arg_unexpected: " + $envArg)
    }
  }
  $sqlEndCount = Count-Occurrences $stdinAll "---SQL-END---"
  if ($sqlEndCount -ne $psqlCount) {
    $reasons += ("stdin_sql_blocks=" + $sqlEndCount +
      " psql_count=" + $psqlCount)
  }
  foreach ($needle in @("BEGIN TRANSACTION READ ONLY;",
                        "statement_timeout", "ROLLBACK;")) {
    $needleCount = Count-Occurrences $stdinAll $needle
    if ($needleCount -ne $psqlCount) {
      $reasons += ("stdin_needle_count " + $needle + "=" +
        $needleCount + " psql_count=" + $psqlCount)
    }
  }
  # Submitted-SQL completeness (stdin record), not
  # returned rows: a failed/timed-out identity call
  # still submitted complete read-only SQL.
  if ($psqlCount -ge 1 -and
      -not $stdinAll.Contains("current_database()")) {
    $reasons += "stdin_identity_sql_incomplete"
  }
  if ($psqlCount -ge 2 -and
      -not $stdinAll.Contains("information_schema")) {
    $reasons += "stdin_discover_sql_incomplete"
  }
  if ($psqlCount -ge 3 -and
      -not $stdinAll.Contains("DB_SIZE|")) {
    $reasons += "stdin_count_sql_incomplete"
  }
  if ($stdinAll -match
      '(?i)\b(insert|update|delete|drop|alter|create|truncate|grant|revoke)\b') {
    $reasons += "stdin_sql_contains_write_keyword"
  }
  # Per-SQL classification contract (aebc7b3 regression):
  # the shim records sql_class/return_file for every psql
  # call, in order identity -> discover -> count, and
  # each complete SQL block carries exactly one unique
  # marker plus its own read-only begin, statement
  # timeout and rollback. The count block contains
  # current_database() (pg_database_size) and must still
  # classify as count, never identity. These are
  # submitted-SQL assertions and apply to failed and
  # timed-out calls too; returned rows are asserted
  # separately by declared outcome below (a wrong
  # Alembic value is printed, a missing required column
  # reaches SCHEMA_MISMATCH, and stderr-on-success ends
  # VERIFIED_READONLY instead of VERSION_MISMATCH only
  # when all SQL actually returned).
  $sqlClassLines = Read-RecordLines "sql_class_all.txt"
  $expectedClassLines = @(
    "sql_class=identity return_file=identity.txt",
    "sql_class=discover return_file=discover.txt",
    "sql_class=count return_file=count.txt")
  if ($sqlClassLines.Count -ne $psqlCount) {
    $reasons += ("sql_class_count=" + $sqlClassLines.Count +
      " psql_count=" + $psqlCount)
  }
  for ($ci = 0; $ci -lt $sqlClassLines.Count; $ci++) {
    if ($ci -ge $expectedClassLines.Count -or
        $sqlClassLines[$ci] -ne $expectedClassLines[$ci]) {
      $reasons += ("sql_class_mismatch index=" + $ci +
        " actual=" + $sqlClassLines[$ci])
    }
  }
  $sqlBlocks = @($stdinAll -split "---SQL-END---" |
    Where-Object { $_.Trim() -ne "" })
  if ($sqlBlocks.Count -ne $psqlCount) {
    $reasons += ("stdin_sql_block_split=" + $sqlBlocks.Count +
      " psql_count=" + $psqlCount)
  }
  $kindMarkers = @("'IDENTITY|'", "information_schema.tables",
                   "'DB_SIZE|'")
  for ($bi = 0; $bi -lt $sqlBlocks.Count; $bi++) {
    $block = $sqlBlocks[$bi]
    foreach ($blockNeedle in @("BEGIN TRANSACTION READ ONLY;",
                               "statement_timeout", "ROLLBACK;")) {
      if (-not $block.Contains($blockNeedle)) {
        $reasons += ("sql_block_incomplete index=" + $bi +
          " missing=" + $blockNeedle)
      }
    }
    $markerHits = 0
    foreach ($kindMarker in $kindMarkers) {
      if ($block.Contains($kindMarker)) { $markerHits += 1 }
    }
    if ($markerHits -ne 1) {
      $reasons += ("sql_block_marker_hits index=" + $bi +
        " hits=" + $markerHits)
    }
    if ($bi -lt $kindMarkers.Count -and
        -not $block.Contains($kindMarkers[$bi])) {
      $reasons += ("sql_block_kind_mismatch index=" + $bi)
    }
  }
  if ($sqlBlocks.Count -ge 3 -and
      -not $sqlBlocks[2].Contains("current_database()")) {
    $reasons += "count_sql_current_database_counterexample_missing"
  }
  # Returned rows by declared outcome, never by psql
  # call count: identity_sql_failed/timeout submitted
  # one psql call but returned no IDENTITY row, while
  # all_sql_returned must return exactly one exact
  # IDENTITY row plus discover/count rows. Failure and
  # timeout additionally require their markers, nonzero
  # exit, QUERY_FAILED, no VERIFIED_READONLY, and
  # (timeout) bounded elapsed. See helper for the full
  # contract and its static positive/negative examples.
  $outcomeReasons = Get-SqlOutcomeReasons `
    -Outcome $SqlOutcome -StdoutText $stdout `
    -ExpectedStatus $ExpectedStatus -ExitCode $exitCode `
    -PsqlCount $psqlCount `
    -ExpectedIdentityRow $ExpectedIdentityRow `
    -ElapsedSec $elapsedSec
  foreach ($outcomeReason in $outcomeReasons) {
    $reasons += $outcomeReason
  }
  if ($ExpectedSubstring -and
      -not $stdout.Contains($ExpectedSubstring)) {
    $reasons += ("expected_substring_missing: " +
      $ExpectedSubstring)
  }
  $logMatches = [regex]::Matches($stdout, 'log=([^\r\n]+)')
  if ($logMatches.Count -lt 1) {
    $reasons += "log_path_missing"
  } else {
    $logPath = $logMatches[$logMatches.Count - 1].Groups[1].Value.Trim()
    if (-not (Test-Path -LiteralPath $logPath)) {
      $reasons += "log_file_missing"
    } else {
      $logText = [System.IO.File]::ReadAllText($logPath)
      if ((Count-Occurrences $logText `
          "BUSINESS_DB_AUDIT_STATUS=") -ne 1) {
        $reasons += "log_status_line_count_not_one"
      }
    }
  }
  $ok = ($reasons.Count -eq 0)
  $result = "FAIL"
  if ($ok) { $result = "PASS"; $script:PassCount += 1 }
  else { $script:FailCount += 1 }
  Write-Host ("scenario=" + $ScenarioName +
    " expected_status=" + $ExpectedStatus +
    " actual_status=" + $actualStatus +
    " expected_exit_code=" + $ExpectedExit +
    " actual_exit_code=" + $exitCode +
    " selected_container=" + $selectedContainer +
    " exec_count=" + $targets.Count +
    " psql_count=" + $psqlCount +
    " sql_outcome=" + $SqlOutcome +
    " elapsed_sec=" + [math]::Round($elapsedSec, 1) +
    " result=" + $result)
  if (-not $ok) {
    foreach ($reason in $reasons) {
      Write-Host ("  failure_reason=" + $reason)
    }
    Write-Host $stdout
    if ($stderr.Trim() -ne "") { Write-Host $stderr }
  }
  return $stdout
}
function Write-RecordingCmdStub($StubPath, $CountFileName,
                                $EchoText) {
  # Alternative docker command for guard scenarios: it ONLY
  # records how many times it was invoked (one line per call)
  # so a mismatch can be proven by a zero call count on the
  # wrong target itself, never by an empty exec record alone.
  $stubLines = @(
    "@echo off",
    ("echo call>>`"%SHIM_DIR%\" + $CountFileName + "`""),
    ("echo " + $EchoText),
    "exit /b 9")
  [System.IO.File]::WriteAllText(
    $StubPath, (($stubLines -join "`r`n") + "`r`n"),
    [System.Text.Encoding]::ASCII)
}
function Run-ShimGuardScenario($ScenarioName, $Mode) {
  $script:ScenarioCount += 1
  Reset-RecordFiles
  $env:SHIM_DIR = $ShimDir
  $savedPath = $env:PATH
  $guardThrew = $false
  $guardMessage = ""
  $expectedFragment = ""
  $expectedExitFragment = ""
  $altCountFile = ""
  try {
    if ($Mode -eq "missing") {
      $env:PATH = $ShimDir + ";" + $savedPath
      $expectedFragment = "shim_missing"
      [void](Assert-ShimHit (Join-Path $WorkRoot `
        "missing-shim\docker.cmd"))
    } elseif ($Mode -eq "invalid") {
      $invalidDir = Join-Path $WorkRoot "invalid-shim"
      New-Item -ItemType Directory -Force -Path $invalidDir |
        Out-Null
      $invalidPath = Join-Path $invalidDir "docker.cmd"
      Write-RecordingCmdStub $invalidPath `
        "invalid_docker_calls.txt" "not_a_shim"
      $env:PATH = $invalidDir + ";" + $savedPath
      $expectedFragment = "shim_invalid"
      $altCountFile = "invalid_docker_calls.txt"
      [void](Assert-ShimHit $invalidPath)
    } elseif ($Mode -eq "type") {
      $typeDir = Join-Path $WorkRoot "type-shim"
      New-Item -ItemType Directory -Force -Path $typeDir |
        Out-Null
      $typePath = Join-Path $typeDir "docker.ps1"
      $typeLines = @(
        "[System.IO.File]::AppendAllText(",
        "  (Join-Path `$env:SHIM_DIR 'type_docker_calls.txt'),",
        "  `"call`r`n`")",
        "Write-Output 'TYPE_DOCKER_CALLED'",
        "exit 9")
      [System.IO.File]::WriteAllText(
        $typePath, (($typeLines -join "`r`n") + "`r`n"),
        [System.Text.Encoding]::ASCII)
      $env:PATH = $typeDir + ";" + $ShimDir + ";" + $savedPath
      $expectedFragment = "shim_type_mismatch"
      $expectedExitFragment = "exit=5"
      $altCountFile = "type_docker_calls.txt"
      [void](Assert-ShimHit $ShimPath)
    } else {
      $otherDir = Join-Path $WorkRoot "other-shim"
      New-Item -ItemType Directory -Force -Path $otherDir |
        Out-Null
      $otherPath = Join-Path $otherDir "docker.cmd"
      Write-RecordingCmdStub $otherPath `
        "wrong_docker_calls.txt" "WRONG_DOCKER_CALLED"
      $env:PATH = $otherDir + ";" + $savedPath
      $expectedFragment = "shim_resolution_mismatch"
      $expectedExitFragment = "exit=4"
      $altCountFile = "wrong_docker_calls.txt"
      [void](Assert-ShimHit $ShimPath)
    }
  } catch {
    $guardThrew = $true
    $guardMessage = $_.Exception.Message
  } finally { $env:PATH = $savedPath }
  $targets = Read-RecordLines "exec_targets_all.txt"
  $probeCalls = Read-RecordLines "probe_calls_all.txt"
  $dockerCalls = Read-RecordLines "docker_calls_all.txt"
  $altCalls = @()
  if ($altCountFile) {
    $altCalls = Read-RecordLines $altCountFile
  }
  $reasons = @()
  if (-not $guardThrew) { $reasons += "guard_did_not_throw" }
  if ($guardThrew -and
      -not $guardMessage.Contains($expectedFragment)) {
    $reasons += ("guard_fragment_missing expected=" +
      $expectedFragment)
  }
  # The child must fail for the designed reason (probe exit
  # 4/5), never merely mention the fragment: a child parse
  # error echoes probe source text containing the fragment
  # and must not pass as a guard success (6de923e lesson).
  if ($expectedExitFragment -and
      -not $guardMessage.Contains($expectedExitFragment)) {
    $reasons += ("guard_exit_fragment_missing expected=" +
      $expectedExitFragment)
  }
  if ($altCalls.Count -ne 0) {
    $reasons += ("alternative_docker_call_count=" +
      $altCalls.Count)
  }
  if ($probeCalls.Count -ne 0) {
    $reasons += ("shim_probe_call_count=" + $probeCalls.Count)
  }
  if ($dockerCalls.Count -ne 0) {
    $reasons += ("docker_call_count=" + $dockerCalls.Count)
  }
  if ($targets.Count -ne 0) {
    $reasons += ("exec_target_count=" + $targets.Count)
  }
  $ok = ($reasons.Count -eq 0)
  $result = "FAIL"
  if ($ok) { $result = "PASS"; $script:PassCount += 1 }
  else { $script:FailCount += 1 }
  Write-Host ("scenario=" + $ScenarioName +
    " expected_status=SHIM_GUARD_FAIL_CLOSED" +
    " actual_status=" +
    $(if ($guardThrew) { "SHIM_GUARD_FAIL_CLOSED" } else { "NONE" }) +
    " expected_exit_code=none actual_exit_code=none" +
    " selected_container=none exec_count=" + $targets.Count +
    " psql_count=0" +
    " alternative_call_count=" + $altCalls.Count +
    " probe_call_count=" + $probeCalls.Count +
    " result=" + $result)
  if (-not $ok) {
    foreach ($reason in $reasons) {
      Write-Host ("  failure_reason=" + $reason)
    }
    Write-Host ("  failure_reason=guard_message=" + $guardMessage)
  }
}
function Get-LogPathFromStdout($StdoutText) {
  $logMatches = [regex]::Matches($StdoutText, 'log=([^\r\n]+)')
  if ($logMatches.Count -lt 1) { return "" }
  return $logMatches[$logMatches.Count - 1].Groups[1].Value.Trim()
}
function Run-LogUniquenessScenario($ScenarioName,
                                   $ProjectDirPath) {
  # Rapid sequential runs plus two concurrent runs of the main
  # script: every run must get a distinct GUID log path, each
  # log must hold exactly its own status line, and earlier
  # logs must stay byte-identical (never cleared/overwritten).
  $script:ScenarioCount += 1
  Reset-RecordFiles
  $env:SHIM_DIR = $ShimDir
  $savedPath = $env:PATH
  $env:PATH = $ShimDir + ";" + $savedPath
  $reasons = @()
  $children = @()
  try {
    try {
      [void](Assert-ShimHit $ShimPath)
    } catch {
      $reasons += ("shim_guard_failed: " + $_.Exception.Message)
    }
    if ($reasons.Count -eq 0) {
      $powershellExe = Join-Path $PSHOME "powershell.exe"
      $mainArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", $MainScript, "-ProjectDir", $ProjectDirPath)
      $children += Invoke-ChildProcess $powershellExe $mainArgs 180
      $children += Invoke-ChildProcess $powershellExe $mainArgs 180
      # Concurrent runs share only the log directory (the
      # collision surface under test); each gets its own shim
      # directory so shim stdin/record files cannot race.
      $shimDirB = Join-Path $WorkRoot "shim-b"
      New-Item -ItemType Directory -Force -Path $shimDirB |
        Out-Null
      foreach ($shimFile in @("docker.cmd", "inspect-idgood.json",
          "env_user.txt", "env_db.txt", "identity.txt",
          "discover.txt", "count.txt")) {
        Copy-Item -LiteralPath (Join-Path $ShimDir $shimFile) `
          -Destination (Join-Path $shimDirB $shimFile) -Force
      }
      $savedShimDir = $env:SHIM_DIR
      try {
        $env:SHIM_DIR = $shimDirB
        $env:PATH = $shimDirB + ";" + $savedPath
        [void](Assert-ShimHit (Join-Path $shimDirB "docker.cmd"))
        $env:SHIM_DIR = $ShimDir
        $env:PATH = $ShimDir + ";" + $savedPath
        $handleA = Start-ChildProcess $powershellExe $mainArgs
        $env:SHIM_DIR = $shimDirB
        $env:PATH = $shimDirB + ";" + $savedPath
        $handleB = Start-ChildProcess $powershellExe $mainArgs
      } finally {
        $env:SHIM_DIR = $savedShimDir
        $env:PATH = $ShimDir + ";" + $savedPath
      }
      $children += Wait-ChildProcess $handleA 180
      $children += Wait-ChildProcess $handleB 180
    }
  } catch {
    $reasons += ("log_scenario_exception: " +
      $_.Exception.Message)
  } finally { $env:PATH = $savedPath }
  $logPaths = @()
  $logTexts = @()
  foreach ($child in $children) {
    if ($child.TimedOut) { $reasons += "child_timed_out" }
    if ($child.ExitCode -ne 0) {
      $reasons += ("exit_mismatch actual=" + $child.ExitCode)
    }
    if ($child.StdErr.Trim() -ne "") {
      $reasons += "child_stderr_not_empty"
    }
    if ((Count-Occurrences $child.StdOut `
        "BUSINESS_DB_AUDIT_STATUS=VERIFIED_READONLY") -ne 1) {
      $reasons += "stdout_status_not_exactly_one_verified"
    }
    # Success outcome: exactly one exact identity row
    # and one count-size row per run (all SQL returned).
    if ((Count-Occurrences $child.StdOut `
        "IDENTITY|private_fund_manager|pfm") -ne 1) {
      $reasons += "stdout_identity_row_not_exactly_one"
    }
    if ((Count-Occurrences $child.StdOut "DB_SIZE|") -ne 1) {
      $reasons += "stdout_db_size_row_not_exactly_one"
    }
    $logPath = Get-LogPathFromStdout $child.StdOut
    if (-not $logPath) {
      $reasons += "log_path_missing"
      continue
    }
    if ([System.IO.Path]::GetFileName($logPath) -notmatch
        '-[0-9a-f]{32}\.log$') {
      $reasons += ("log_name_missing_guid path=" + $logPath)
    }
    if (-not (Test-Path -LiteralPath $logPath)) {
      $reasons += "log_file_missing"
      continue
    }
    $logText = [System.IO.File]::ReadAllText($logPath)
    if ((Count-Occurrences $logText `
        "BUSINESS_DB_AUDIT_STATUS=VERIFIED_READONLY") -ne 1) {
      $reasons += "log_status_not_exactly_one_verified"
    }
    $logPaths += $logPath
    $logTexts += $logText
  }
  if ($children.Count -ne 4) {
    $reasons += ("child_count=" + $children.Count)
  }
  $uniquePaths = @($logPaths | Select-Object -Unique)
  if ($uniquePaths.Count -ne $logPaths.Count -or
      $logPaths.Count -ne 4) {
    $reasons += ("log_paths_not_unique count=" + $logPaths.Count +
      " unique=" + $uniquePaths.Count)
  }
  # Earlier logs unchanged after all later runs finished.
  for ($i = 0; $i -lt $logPaths.Count; $i++) {
    $nowText = [System.IO.File]::ReadAllText($logPaths[$i])
    if ($nowText -ne $logTexts[$i]) {
      $reasons += ("earlier_log_changed index=" + $i)
    }
  }
  $ok = ($reasons.Count -eq 0)
  $result = "FAIL"
  if ($ok) { $result = "PASS"; $script:PassCount += 1 }
  else { $script:FailCount += 1 }
  Write-Host ("scenario=" + $ScenarioName +
    " expected_status=VERIFIED_READONLY" +
    " actual_status=" +
    $(if ($ok) { "VERIFIED_READONLY" } else { "MISMATCH" }) +
    " expected_exit_code=0 actual_exit_code=" +
    $(if ($children.Count -gt 0) {
        $children[$children.Count - 1].ExitCode } else { -99 }) +
    " selected_container=" + $Good +
    " exec_count=" +
    (Read-RecordLines "exec_targets_all.txt").Count +
    " psql_count=unasserted_shared_shim_records" +
    " log_count=" + $logPaths.Count +
    " unique_log_count=" + $uniquePaths.Count +
    " result=" + $result)
  if (-not $ok) {
    foreach ($reason in $reasons) {
      Write-Host ("  failure_reason=" + $reason)
    }
    foreach ($child in $children) {
      Write-Host $child.StdOut
      if ($child.StdErr.Trim() -ne "") {
        Write-Host $child.StdErr
      }
    }
  }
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
  "VERIFIED_READONLY" 0 $Good 5 `
  -SqlOutcome "all_sql_returned")
# 2 unique WRONG container: never selected by fallback, no exec
Reset-Rows
$env:SHIM_ID_LIST = "idwrong"
Write-Inspect "idwrong" "other-db-1" "postgres:16" $true `
  "other-project" "db" $ProjDir
[void](Run-Scenario "unique_wrong" $ProjDir `
  "IDENTITY_MISMATCH" 2 "" 0 `
  -SqlOutcome "no_sql" -ExpectedIdentityRow "")
# 3 multiple postgres, exec must hit the exact-label container
Reset-Rows
$env:SHIM_ID_LIST = "idgood idwrong"
Write-Inspect "idgood" $Good "postgres:16" $true `
  "lianghua-s023" "db" $ProjDir
[void](Run-Scenario "multiple_postgres" $ProjDir `
  "VERIFIED_READONLY" 0 $Good 5 "postgres_image_containers=2" `
  -SqlOutcome "all_sql_returned")
# 4 business container stopped: not started, no exec
Reset-Rows
$env:SHIM_ID_LIST = "idstop"
Write-Inspect "idstop" $Good "postgres:16" $false `
  "lianghua-s023" "db" $ProjDir
[void](Run-Scenario "business_container_stopped" $ProjDir `
  "NOT_ACCESSIBLE" 2 "" 0 `
  -SqlOutcome "no_sql" -ExpectedIdentityRow "")
# 5 working directory mismatch
Reset-Rows
$env:SHIM_ID_LIST = "idwd"
Write-Inspect "idwd" $Good "postgres:16" $true `
  "lianghua-s023" "db" (Join-Path $WorkRoot "somewhere-else")
[void](Run-Scenario "working_dir_mismatch" $ProjDir `
  "IDENTITY_MISMATCH" 2 "" 0 `
  -SqlOutcome "no_sql" -ExpectedIdentityRow "")
# 6 labels missing entirely
Reset-Rows
$env:SHIM_ID_LIST = "idnolab"
Write-Inspect "idnolab" "plain-postgres" "postgres:16" $true `
  $null $null $null
[void](Run-Scenario "labels_missing" $ProjDir `
  "IDENTITY_MISMATCH" 2 "" 0 `
  -SqlOutcome "no_sql" -ExpectedIdentityRow "")
# 7 Chinese path only (no spaces in the project leaf)
Reset-Rows
$CnDir = Join-Path $WorkRoot $CnName
New-Item -ItemType Directory -Force -Path $CnDir | Out-Null
$env:SHIM_ID_LIST = "idcn"
Write-Inspect "idcn" $Good "postgres:16" $true `
  "lianghua-s023" "db" $CnDir
[void](Run-Scenario "chinese_path" $CnDir `
  "VERIFIED_READONLY" 0 $Good 5 `
  -SqlOutcome "all_sql_returned")
# 8 space path only (ASCII leaf with spaces)
Reset-Rows
$SpaceDir = Join-Path $WorkRoot "review dir with spaces"
New-Item -ItemType Directory -Force -Path $SpaceDir | Out-Null
$env:SHIM_ID_LIST = "idspace"
Write-Inspect "idspace" $Good "postgres:16" $true `
  "lianghua-s023" "db" $SpaceDir
[void](Run-Scenario "space_path" $SpaceDir `
  "VERIFIED_READONLY" 0 $Good 5 `
  -SqlOutcome "all_sql_returned")
# 9 Chinese + space combined path
Reset-Rows
$CnSpaceDir = Join-Path $WorkRoot ($CnName + " review")
New-Item -ItemType Directory -Force -Path $CnSpaceDir | Out-Null
$env:SHIM_ID_LIST = "idcnspace"
Write-Inspect "idcnspace" $Good "postgres:16" $true `
  "lianghua-s023" "db" $CnSpaceDir
[void](Run-Scenario "chinese_space_path" $CnSpaceDir `
  "VERIFIED_READONLY" 0 $Good 5 `
  -SqlOutcome "all_sql_returned")
# 10 database identity mismatch (exec happened, read-back fails)
Reset-Rows
Write-Rows "identity.txt" @("IDENTITY|some_other_db|pfm")
$env:SHIM_ID_LIST = "idgood"
Write-Inspect "idgood" $Good "postgres:16" $true `
  "lianghua-s023" "db" $ProjDir
[void](Run-Scenario "db_identity_mismatch" $ProjDir `
  "IDENTITY_MISMATCH" 2 $Good 3 `
  -SqlOutcome "identity_returned" `
  -ExpectedIdentityRow "IDENTITY|some_other_db|pfm")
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
  "VERSION_MISMATCH" 2 $Good 5 "9999_unknown_revision" `
  -SqlOutcome "all_sql_returned")
# 12 required table missing
Reset-Rows
Write-Rows "discover.txt" @(
  "TABLE|alembic_version", "TABLE|quant2_fund_holdings",
  "TABLE|quant2_funds", "TABLE|quant2_news_entity_links",
  "TABLE|quant2_news_items",
  "COLUMN|quant2_funds|code", "COLUMN|quant2_funds|name")
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "required_table_missing" $ProjDir `
  "SCHEMA_MISMATCH" 2 $Good 5 "quant2_fund_nav" `
  -SqlOutcome "all_sql_returned")
# 13 SQL query failure: stderr logged, exit decides, one
# status; identity SQL submitted but no row returned
Reset-Rows
$env:SHIM_FAIL_SQL = "1"
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "sql_query_failed" $ProjDir `
  "QUERY_FAILED" 2 $Good 3 "shim_sql_failure_stderr" `
  -SqlOutcome "identity_sql_failed" `
  -ExpectedIdentityRow "")
# 14 multiple containers with exact labels: ambiguous, no exec
Reset-Rows
$env:SHIM_ID_LIST = "idgood idgood2"
Write-Inspect "idgood" $Good "postgres:16" $true `
  "lianghua-s023" "db" $ProjDir
Write-Inspect "idgood2" "lianghua-s023-db-2" "postgres:16" $true `
  "lianghua-s023" "db" $ProjDir
[void](Run-Scenario "multiple_exact_labels" $ProjDir `
  "IDENTITY_MISMATCH" 2 "" 0 `
  "multiple_containers_with_exact_compose_labels" `
  -SqlOutcome "no_sql" -ExpectedIdentityRow "")
# 15 required column missing
Reset-Rows
Write-Rows "discover.txt" @(
  "TABLE|alembic_version", "TABLE|quant2_fund_holdings",
  "TABLE|quant2_fund_nav", "TABLE|quant2_funds",
  "TABLE|quant2_news_entity_links", "TABLE|quant2_news_items",
  "COLUMN|quant2_funds|name")
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "required_column_missing" $ProjDir `
  "SCHEMA_MISMATCH" 2 $Good 5 "quant2_funds.code" `
  -SqlOutcome "all_sql_returned")
# 16 container env user/db differ: argv uses env values, then
# read-back identity mismatch stops before counting
Reset-Rows
Write-Rows "env_user.txt" @("other_user")
Write-Rows "env_db.txt" @("other_db")
Write-Rows "identity.txt" @("IDENTITY|other_db|other_user")
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "container_env_mismatch" $ProjDir `
  "IDENTITY_MISMATCH" 2 $Good 3 "database_user_mismatch" `
  "other_user" "other_db" `
  -SqlOutcome "identity_returned" `
  -ExpectedIdentityRow "IDENTITY|other_db|other_user")
# 17 container env missing: fail closed before any SQL exec
Reset-Rows
[System.IO.File]::WriteAllText(
  (Join-Path $ShimDir "env_user.txt"), "", $Utf8NoBom)
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "container_env_missing" $ProjDir `
  "QUERY_FAILED" 2 $Good 1 "container_env_missing_or_unsafe" `
  -SqlOutcome "no_sql" -ExpectedIdentityRow "")
# 18 stderr on success is logged, not a failure, not swallowed
Reset-Rows
$env:SHIM_STDERR_SQL = "1"
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "sql_stderr_on_success" $ProjDir `
  "VERIFIED_READONLY" 0 $Good 5 "shim_sql_stderr_marker" `
  -SqlOutcome "all_sql_returned")
# 19 SQL timeout: bounded, explicit status, nonzero exit;
# identity SQL submitted but no row returned
Reset-Rows
$env:SHIM_HANG_SQL = "1"
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "sql_timeout" $ProjDir `
  "QUERY_FAILED" 2 $Good 3 "docker_timeout" "pfm" `
  "private_fund_manager" @("-DockerTimeoutSec", "5") `
  -SqlOutcome "identity_sql_timeout" `
  -ExpectedIdentityRow "")
# 20 docker ps failure
Reset-Rows
$env:SHIM_FAIL_PS = "1"
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "docker_ps_failed" $ProjDir `
  "NOT_ACCESSIBLE" 2 "" 0 "docker_unavailable_or_daemon_stopped" `
  -SqlOutcome "no_sql" -ExpectedIdentityRow "")
# 21 inspect JSON invalid
Reset-Rows
$env:SHIM_ID_LIST = "idbad"
Write-NoBom (Join-Path $ShimDir "inspect-idbad.json") `
  "{not-json`n"
[void](Run-Scenario "inspect_json_invalid" $ProjDir `
  "NOT_ACCESSIBLE" 2 "" 0 "docker_inspect_json_unparseable" `
  -SqlOutcome "no_sql" -ExpectedIdentityRow "")
# 22-25 shim guard: missing / invalid / wrong resolution /
# wrong type all fail closed, invoke no docker command at
# all (alternative call count stays zero) and never run the
# main script
Reset-Rows
Run-ShimGuardScenario "shim_missing_fail_closed" "missing"
Run-ShimGuardScenario "shim_invalid_fail_closed" "invalid"
Run-ShimGuardScenario "shim_wrong_resolution_fail_closed" "wrong"
Run-ShimGuardScenario "shim_type_mismatch_fail_closed" "type"
# 26 owner-profile shape: Chinese + space parent, review leaf
Reset-Rows
$ProfileDir = Join-Path $WorkRoot ($CnName + " profile")
$ProfileProjDir = Join-Path $ProfileDir "lianghua-s023-review"
New-Item -ItemType Directory -Force -Path $ProfileProjDir |
  Out-Null
$env:SHIM_ID_LIST = "idprofile"
Write-Inspect "idprofile" $Good "postgres:16" $true `
  "lianghua-s023" "db" $ProfileProjDir
[void](Run-Scenario "chinese_space_user_profile_path" `
  $ProfileProjDir "VERIFIED_READONLY" 0 $Good 5 `
  -SqlOutcome "all_sql_returned")
# 27 alembic 0010 complete cumulative schema verified
Reset-Rows
Write-Rows "discover.txt" (Get-DiscoverRows0010)
Write-CountRows "0010_quant2_s023d"
$env:SHIM_ID_LIST = "idgood"
Write-Inspect "idgood" $Good "postgres:16" $true `
  "lianghua-s023" "db" $ProjDir
[void](Run-Scenario "alembic_0010_complete" $ProjDir `
  "VERIFIED_READONLY" 0 $Good 5 `
  "alembic_contract=0010_quant2_s023d" `
  -SqlOutcome "all_sql_returned")
# 28 alembic 0010 missing holdings.market column: the
# version string alone never verifies. Assign first, then
# filter the variable: piping the comma-returning call
# directly would hand Where-Object the whole array as one
# object (owner-PC 8d24f7e). The expected substring is the
# full specific reason, proving the designated column
# defect, not an earlier missing-required-table finish.
Reset-Rows
$rows0010All = Get-DiscoverRows0010
$rows0010Missing = @($rows0010All |
  Where-Object {
    $_ -ne "COLUMN|quant2_fund_holdings|market" })
Write-Rows "discover.txt" $rows0010Missing
Write-CountRows "0010_quant2_s023d"
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "alembic_0010_missing_holdings_column" `
  $ProjDir `
  "SCHEMA_MISMATCH" 2 $Good 5 `
  "missing_version_contract_columns=quant2_fund_holdings.market alembic=0010_quant2_s023d" `
  -SqlOutcome "all_sql_returned")
# 29 alembic 0011 complete cumulative schema verified,
# narrowed explicitly to the business DB baseline
Reset-Rows
Write-Rows "discover.txt" (Get-DiscoverRows0011)
Write-CountRows "0011_quant2_s023e"
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "alembic_0011_complete" $ProjDir `
  "VERIFIED_READONLY" 0 $Good 5 `
  "alembic_contract=0011_quant2_s023e" "pfm" `
  "private_fund_manager" `
  @("-ExpectedAlembic", "0011_quant2_s023e") `
  -SqlOutcome "all_sql_returned")
# 30 alembic 0011 missing impacts table (assign first,
# then filter the variable; full specific reason asserted)
Reset-Rows
$rows0011All = Get-DiscoverRows0011
$rows0011NoImpacts = @($rows0011All |
  Where-Object {
    $_ -ne "TABLE|quant2_news_fund_impacts" -and
    -not $_.StartsWith(
      "COLUMN|quant2_news_fund_impacts|") })
Write-Rows "discover.txt" $rows0011NoImpacts
Write-CountRows "0011_quant2_s023e"
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "alembic_0011_missing_impacts_table" `
  $ProjDir `
  "SCHEMA_MISMATCH" 2 $Good 5 `
  "missing_version_contract_tables=quant2_news_fund_impacts alembic=0011_quant2_s023e" `
  -SqlOutcome "all_sql_returned")
# 31 alembic 0011 missing news ingestion_mode column
# (assign first, then filter; full specific reason)
Reset-Rows
$rows0011AllCol = Get-DiscoverRows0011
$rows0011MissingCol = @($rows0011AllCol |
  Where-Object {
    $_ -ne "COLUMN|quant2_news_items|ingestion_mode" })
Write-Rows "discover.txt" $rows0011MissingCol
Write-CountRows "0011_quant2_s023e"
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "alembic_0011_missing_column" `
  $ProjDir "SCHEMA_MISMATCH" 2 $Good 5 `
  "missing_version_contract_columns=quant2_news_items.ingestion_mode alembic=0011_quant2_s023e" `
  -SqlOutcome "all_sql_returned")
# 32 narrowing mismatch: allowed 0009 actual vs explicit
# 0011 expectation is VERSION_MISMATCH, never verified
Reset-Rows
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "alembic_expected_narrowing_mismatch" `
  $ProjDir "VERSION_MISMATCH" 2 $Good 5 `
  "expected_alembic=0011_quant2_s023e" "pfm" `
  "private_fund_manager" `
  @("-ExpectedAlembic", "0011_quant2_s023e") `
  -SqlOutcome "all_sql_returned")
# 33 unknown expected version can never widen the allow
# set: rejected before any docker exec
Reset-Rows
$env:SHIM_ID_LIST = "idgood"
[void](Run-Scenario "alembic_expected_unknown_rejected" `
  $ProjDir "VERSION_MISMATCH" 2 "" 0 `
  "expected_alembic_not_in_allowed_set" "pfm" `
  "private_fund_manager" `
  @("-ExpectedAlembic", "9999_unknown_revision") `
  -SqlOutcome "no_sql" -ExpectedIdentityRow "")
# 34 log uniqueness: rapid sequential + concurrent main runs
# get distinct GUID log paths, each with its own status, and
# earlier logs stay unchanged
Reset-Rows
$env:SHIM_ID_LIST = "idgood"
Write-Inspect "idgood" $Good "postgres:16" $true `
  "lianghua-s023" "db" $ProjDir
Run-LogUniquenessScenario "log_unique_rapid_concurrent" $ProjDir
Reset-Rows

# Independent static checks (not dynamic scenarios): automatic
# variable collisions plus the W1 transport contract in the
# main, selftest and entry scripts.
$script:StaticCount = 0
$script:StaticFailCount = 0
function Add-StaticCheck($CheckName, $Condition) {
  $script:StaticCount += 1
  if ($Condition) {
    Write-Host ("static_check PASS name=" + $CheckName)
  } else {
    $script:StaticFailCount += 1
    Write-Host ("static_check FAIL name=" + $CheckName)
  }
}
$mainText = Get-Content -LiteralPath $MainScript -Raw
$autoVars = @("matches", "error", "host", "profile", "pid",
  "home", "lastexitcode", "psversiontable", "foreach",
  "switch", "input", "args", "myinvocation", "pscmdlet",
  "executioncontext", "pscommandpath", "psscriptroot")
foreach ($autoVar in $autoVars) {
  $pattern = "(?im)^\s*\$" + $autoVar + "\s*="
  Add-StaticCheck ("automatic_variable_" + $autoVar) `
    (-not ($mainText -match $pattern))
}
Add-StaticCheck "automatic_variable_matches_anywhere" `
  (-not ($mainText -match '(?i)\$matches\b'))
Add-StaticCheck "main_no_container_shell" `
  (-not $mainText.Contains("sh -c"))
Add-StaticCheck "main_no_native_pipeline" `
  (-not ($mainText -match '\|\s*&\s*docker'))
Add-StaticCheck "main_no_pipe_separator_arg" `
  (-not $mainText.Contains('-F "|"'))
Add-StaticCheck "main_no_password_env_read" `
  (-not $mainText.Contains("POSTGRES_PASSWORD"))
Add-StaticCheck "main_printenv_user_db" `
  ($mainText.Contains('"printenv", $EnvName') -and
   $mainText.Contains('Get-ContainerEnvValue "POSTGRES_USER"') -and
   $mainText.Contains('Get-ContainerEnvValue "POSTGRES_DB"'))
Add-StaticCheck "main_utf8_stdin_bytes" `
  ($mainText.Contains('UTF8Encoding($false)') -and
   $mainText.Contains("RedirectStandardInput") -and
   $mainText.Contains("StandardInput.BaseStream.Write"))
Add-StaticCheck "main_process_start_info" `
  ($mainText.Contains("System.Diagnostics.ProcessStartInfo") -and
   $mainText.Contains('UseShellExecute = $false'))
Add-StaticCheck "main_safe_argv_whitelist" `
  ($mainText.Contains("Test-SafeDockerArg") -and
   $mainText.Contains("unsafe_docker_argument_rejected"))
# Returned-row outcome contract, EXECUTED here on
# synthetic examples and folded into the next check so
# the locked static total was 51 before the alembic contract check made it 52. Positives: all SQL
# returned, identity-only mismatch, no SQL, SQL failure
# and SQL timeout each pass with their own markers.
# Negatives must all be rejected: success with zero or
# wrong IDENTITY row, missing count rows, failure or
# timeout carrying an IDENTITY row or VERIFIED, missing
# failure/timeout markers, zero exit on failure,
# timeout elapsed unbounded (31s) or absent (1s), no-SQL
# carrying a row, and an undeclared outcome.
$outcomeAllOk = "IDENTITY|private_fund_manager|pfm`n" +
  "TABLE|quant2_funds`nDB_SIZE|10 MB`n" +
  "ALEMBIC|0009_quant2_s023`nCOUNT|quant2_funds|1`n" +
  "BUSINESS_DB_AUDIT_STATUS=VERIFIED_READONLY`n"
$outcomeIdentOnly = "IDENTITY|some_other_db|pfm`n" +
  "BUSINESS_DB_AUDIT_STATUS=IDENTITY_MISMATCH`n"
$outcomeNoSql = "BUSINESS_DB_AUDIT_STATUS=" +
  "IDENTITY_MISMATCH`n"
$outcomeFailed = "docker_stderr[psql]: " +
  "shim_sql_failure_stderr`n" +
  "docker_exit step=psql exit_code=1`n" +
  "BUSINESS_DB_AUDIT_STATUS=QUERY_FAILED`n" +
  "reason=identity_query_failed`n"
$outcomeTimeout = "docker_timeout step=psql " +
  "timeout_sec=5`n" +
  "BUSINESS_DB_AUDIT_STATUS=QUERY_FAILED`n" +
  "reason=identity_query_failed`n"
$outcomePositivesOk = (
  (Get-SqlOutcomeReasons -Outcome "all_sql_returned" `
    -StdoutText $outcomeAllOk `
    -ExpectedStatus "VERIFIED_READONLY" -ExitCode 0 `
    -PsqlCount 3 `
    -ExpectedIdentityRow "IDENTITY|private_fund_manager|pfm" `
    -ElapsedSec 1).Count -eq 0 -and
  (Get-SqlOutcomeReasons -Outcome "identity_returned" `
    -StdoutText $outcomeIdentOnly `
    -ExpectedStatus "IDENTITY_MISMATCH" -ExitCode 2 `
    -PsqlCount 1 `
    -ExpectedIdentityRow "IDENTITY|some_other_db|pfm" `
    -ElapsedSec 1).Count -eq 0 -and
  (Get-SqlOutcomeReasons -Outcome "no_sql" `
    -StdoutText $outcomeNoSql `
    -ExpectedStatus "IDENTITY_MISMATCH" -ExitCode 2 `
    -PsqlCount 0 -ExpectedIdentityRow "" `
    -ElapsedSec 1).Count -eq 0 -and
  (Get-SqlOutcomeReasons -Outcome "identity_sql_failed" `
    -StdoutText $outcomeFailed `
    -ExpectedStatus "QUERY_FAILED" -ExitCode 2 `
    -PsqlCount 1 -ExpectedIdentityRow "" `
    -ElapsedSec 1).Count -eq 0 -and
  (Get-SqlOutcomeReasons -Outcome "identity_sql_timeout" `
    -StdoutText $outcomeTimeout `
    -ExpectedStatus "QUERY_FAILED" -ExitCode 2 `
    -PsqlCount 1 -ExpectedIdentityRow "" `
    -ElapsedSec 6).Count -eq 0)
$outcomeNegativesOk = (
  (Get-SqlOutcomeReasons -Outcome "all_sql_returned" `
    -StdoutText ($outcomeAllOk.Replace(
      "IDENTITY|private_fund_manager|pfm`n", "")) `
    -ExpectedStatus "VERIFIED_READONLY" -ExitCode 0 `
    -PsqlCount 3 `
    -ExpectedIdentityRow "IDENTITY|private_fund_manager|pfm" `
    -ElapsedSec 1).Count -gt 0 -and
  (Get-SqlOutcomeReasons -Outcome "all_sql_returned" `
    -StdoutText ($outcomeAllOk.Replace(
      "private_fund_manager|pfm", "other_db|pfm")) `
    -ExpectedStatus "VERIFIED_READONLY" -ExitCode 0 `
    -PsqlCount 3 `
    -ExpectedIdentityRow "IDENTITY|private_fund_manager|pfm" `
    -ElapsedSec 1).Count -gt 0 -and
  (Get-SqlOutcomeReasons -Outcome "all_sql_returned" `
    -StdoutText ($outcomeAllOk.Replace(
      "DB_SIZE|10 MB`n", "")) `
    -ExpectedStatus "VERIFIED_READONLY" -ExitCode 0 `
    -PsqlCount 3 `
    -ExpectedIdentityRow "IDENTITY|private_fund_manager|pfm" `
    -ElapsedSec 1).Count -gt 0 -and
  (Get-SqlOutcomeReasons -Outcome "identity_returned" `
    -StdoutText $outcomeNoSql `
    -ExpectedStatus "IDENTITY_MISMATCH" -ExitCode 2 `
    -PsqlCount 1 `
    -ExpectedIdentityRow "IDENTITY|some_other_db|pfm" `
    -ElapsedSec 1).Count -gt 0 -and
  (Get-SqlOutcomeReasons -Outcome "identity_sql_failed" `
    -StdoutText ($outcomeFailed +
      "IDENTITY|private_fund_manager|pfm`n") `
    -ExpectedStatus "QUERY_FAILED" -ExitCode 2 `
    -PsqlCount 1 -ExpectedIdentityRow "" `
    -ElapsedSec 1).Count -gt 0 -and
  (Get-SqlOutcomeReasons -Outcome "identity_sql_failed" `
    -StdoutText ($outcomeFailed + "VERIFIED_READONLY`n") `
    -ExpectedStatus "QUERY_FAILED" -ExitCode 2 `
    -PsqlCount 1 -ExpectedIdentityRow "" `
    -ElapsedSec 1).Count -gt 0 -and
  (Get-SqlOutcomeReasons -Outcome "identity_sql_failed" `
    -StdoutText ($outcomeFailed.Replace(
      "shim_sql_failure_stderr", "other_stderr")) `
    -ExpectedStatus "QUERY_FAILED" -ExitCode 2 `
    -PsqlCount 1 -ExpectedIdentityRow "" `
    -ElapsedSec 1).Count -gt 0 -and
  (Get-SqlOutcomeReasons -Outcome "identity_sql_failed" `
    -StdoutText $outcomeFailed `
    -ExpectedStatus "QUERY_FAILED" -ExitCode 0 `
    -PsqlCount 1 -ExpectedIdentityRow "" `
    -ElapsedSec 1).Count -gt 0 -and
  (Get-SqlOutcomeReasons -Outcome "identity_sql_timeout" `
    -StdoutText ($outcomeTimeout +
      "IDENTITY|private_fund_manager|pfm`n") `
    -ExpectedStatus "QUERY_FAILED" -ExitCode 2 `
    -PsqlCount 1 -ExpectedIdentityRow "" `
    -ElapsedSec 6).Count -gt 0 -and
  (Get-SqlOutcomeReasons -Outcome "identity_sql_timeout" `
    -StdoutText ($outcomeTimeout + "VERIFIED_READONLY`n") `
    -ExpectedStatus "QUERY_FAILED" -ExitCode 2 `
    -PsqlCount 1 -ExpectedIdentityRow "" `
    -ElapsedSec 6).Count -gt 0 -and
  (Get-SqlOutcomeReasons -Outcome "identity_sql_timeout" `
    -StdoutText ($outcomeTimeout.Replace(
      "docker_timeout", "docker_slow")) `
    -ExpectedStatus "QUERY_FAILED" -ExitCode 2 `
    -PsqlCount 1 -ExpectedIdentityRow "" `
    -ElapsedSec 6).Count -gt 0 -and
  (Get-SqlOutcomeReasons -Outcome "identity_sql_timeout" `
    -StdoutText $outcomeTimeout `
    -ExpectedStatus "QUERY_FAILED" -ExitCode 2 `
    -PsqlCount 1 -ExpectedIdentityRow "" `
    -ElapsedSec 31).Count -gt 0 -and
  (Get-SqlOutcomeReasons -Outcome "identity_sql_timeout" `
    -StdoutText $outcomeTimeout `
    -ExpectedStatus "QUERY_FAILED" -ExitCode 2 `
    -PsqlCount 1 -ExpectedIdentityRow "" `
    -ElapsedSec 1).Count -gt 0 -and
  (Get-SqlOutcomeReasons -Outcome "no_sql" `
    -StdoutText ($outcomeNoSql +
      "IDENTITY|private_fund_manager|pfm`n") `
    -ExpectedStatus "IDENTITY_MISMATCH" -ExitCode 2 `
    -PsqlCount 0 -ExpectedIdentityRow "" `
    -ElapsedSec 1).Count -gt 0 -and
  (Get-SqlOutcomeReasons -Outcome "" `
    -StdoutText $outcomeAllOk `
    -ExpectedStatus "VERIFIED_READONLY" -ExitCode 0 `
    -PsqlCount 3 `
    -ExpectedIdentityRow "IDENTITY|private_fund_manager|pfm" `
    -ElapsedSec 1).Count -gt 0)
Add-StaticCheck "main_stderr_logged_exit_decides" `
  ($mainText.Contains("docker_stderr[") -and
   $mainText.Contains("docker_timeout") -and
   $outcomePositivesOk -and $outcomeNegativesOk)
Add-StaticCheck "main_readonly_sql_contract" `
  ($mainText.Contains("BEGIN TRANSACTION READ ONLY") -and
   $mainText.Contains("ROLLBACK") -and
   $mainText.Contains("statement_timeout") -and
   $mainText.Contains("ON_ERROR_STOP=1") -and
   $mainText.Contains("SELECT 'IDENTITY|'") -and
   $mainText.Contains("information_schema.tables") -and
   $mainText.Contains("SELECT 'DB_SIZE|'") -and
   $mainText.Contains(
     "pg_database_size(current_database())"))
Add-StaticCheck "main_unique_status_guard" `
  ($mainText.Contains('$script:Finished') -and
   $mainText.Contains("unexpected_exception"))
$selfText = Get-Content -LiteralPath $PSCommandPath -Raw
# Shim argv contract folded into this check so the locked
# static total note (52 with alembic contract check): cmd batch delimiters include
# equals, so the shim must check the split ON_ERROR_STOP
# name/value tokens at %~6/%~7, -At at %~8, -U at %~9,
# shift exactly four times, report a fixed bad-argv reason
# token, and never check %~6 against the joined form.
# Needles are concatenated so this check cannot match its
# own source text instead of the shim lines.
Add-StaticCheck "selftest_shim_guard_probe" `
  ($selfText.Contains("Assert-ShimHit") -and
   $selfText.Contains("SHIM_PROBE_OK") -and
   $selfText.Contains("LIANGHUA_DOCKER_SHIM_W1") -and
   $selfText.Contains(
     ('if not `' + '"%~6`' + '"==`"' +
      'ON_ERROR_STOP`' + '"')) -and
   $selfText.Contains(
     ('if not `' + '"%~7`' + '"==`"' + '1`' + '"')) -and
   $selfText.Contains(
     ('if not `' + '"%~8`' + '"==`"' + '-At`' + '"')) -and
   $selfText.Contains(
     ('if not `' + '"%~9`' + '"==`"' + '-U`' + '"')) -and
   -not $selfText.Contains(
     ('ON_ERROR_STOP' + '=1`' + '" goto')) -and
   $selfText.Contains(
     ('shim_bad_exec_argv' + ' reason=')) -and
   $selfText.Contains(
     ('psql_on_error_' + 'stop_value')) -and
   ([regex]::Matches($selfText,
     [regex]::Escape(('"' + 'shift' + '",')))).Count -eq 4 -and
   $selfText.Contains(('SHIM_SQL_CLASS=' + 'count')) -and
   $selfText.Contains(('SHIM_SQL_RETURN=' + 'count.txt')) -and
   $selfText.Contains(('SHIM_SQL_CLASS=' + 'identity')) -and
   $selfText.Contains(('SHIM_SQL_RETURN=' + 'identity.txt')) -and
   $selfText.Contains(('SHIM_SQL_CLASS=' + 'discover')) -and
   $selfText.Contains(('SHIM_SQL_RETURN=' + 'discover.txt')) -and
   $selfText.Contains(('sql_class=' + '%SHIM_SQL_CLASS%')) -and
   $selfText.Contains(('shim_sql_class_' + 'unknown')) -and
   $selfText.Contains(('shim_sql_class_' + 'ambiguous')) -and
   $selfText.Contains(('dsql' + 'ambiguous')) -and
   $selfText.Contains(('dsql' + 'unknown')) -and
   -not $selfText.Contains(
     ('findstr /C:' + '\"current_' + 'database\"')) -and
   -not $selfText.Contains(('goto ' + 'dident')) -and
   -not $selfText.Contains(('goto ' + 'ddisc')) -and
   $selfText.IndexOf(('SHIM_SQL_CLASS=' + 'count')) -lt
     $selfText.IndexOf('SHIM_HANG_SQL') -and
   $selfText.IndexOf(('SHIM_SQL_CLASS=' + 'count')) -lt
     $selfText.IndexOf('SHIM_FAIL_SQL'))
Add-StaticCheck "selftest_no_merged_stderr" `
  (-not $selfText.Contains("2>" + "&1"))
# Literal-needle checks are EXECUTED, not merely present in
# source: single-quoted needles keep $false literal, and the
# double-quoted expansion forms must NOT match the main text
# (negative control), so an expansion regression fails here.
Add-StaticCheck "literal_needle_utf8_no_expansion" `
  ($mainText.Contains('UTF8Encoding($false)') -and
   -not $mainText.Contains('UTF8Encoding(False)'))
Add-StaticCheck "literal_needle_useshell_no_expansion" `
  ($mainText.Contains('UseShellExecute = $false') -and
   -not $mainText.Contains('UseShellExecute = False'))
# No Contains or -match argument in this file may be a
# double-quoted string containing a dollar sign, where a
# variable would expand instead of matching literally.
$dq = [string][char]34
$containsDqPattern = '\.Contains\(' + $dq + '[^' + $dq +
  ']*\$'
$matchDqPattern = '-match\s+' + $dq + '[^' + $dq + ']*\$'
Add-StaticCheck "selftest_no_dq_dollar_contains" `
  (-not ($selfText -match $containsDqPattern))
Add-StaticCheck "selftest_no_dq_dollar_match" `
  (-not ($selfText -match $matchDqPattern))
# Guard order, executed as index comparisons over the source:
# resolve, then type/path comparison, then invocation of the
# verified full path; no bare docker probe invocation remains.
$resolveIdx = $selfText.IndexOf('Get-Command docker -All')
$typeIdx = $selfText.IndexOf('shim_type_mismatch')
$pathIdx = $selfText.IndexOf('shim_resolution_mismatch')
$invokeIdx = $selfText.IndexOf('& $expectedPath')
Add-StaticCheck "shim_guard_resolve_compare_invoke_order" `
  ($resolveIdx -ge 0 -and $typeIdx -gt $resolveIdx -and
   $pathIdx -gt $resolveIdx -and $invokeIdx -gt $typeIdx -and
   $invokeIdx -gt $pathIdx)
Add-StaticCheck "shim_guard_no_bare_docker_probe" `
  (-not $selfText.Contains('& docker ' + '__shim_probe__'))
Add-StaticCheck "shim_guard_alternative_call_count" `
  ($selfText.Contains("wrong_docker_calls.txt") -and
   $selfText.Contains("type_docker_calls.txt") -and
   $selfText.Contains("alternative_call_count="))
# Probe transport regression (owner-PC 6de923e parse
# failure): one here-string literal via EncodedCommand.
# Needles that must be ABSENT are built by concatenation
# so the check cannot match its own source text, and the
# contiguous-call needles are built the same way so only
# the probe literal itself can satisfy them.
# Forbidden-transport detector, executed below on this
# file (must be clean) and on assembled variant samples
# (must all be caught): a plain command argument in
# single or double quotes, with zero, one or two spaces
# inside the quotes, or bare; and a semicolon separator
# join in single or double quotes with zero, one or two
# spaces around the semicolon or before the quote. This
# is a static source scan of the enumerated quote/space
# forms only: it does not prove PowerShell dynamics and
# does not cover runtime-built separators or argument
# strings assembled at run time. PS5.1 dynamic behaviour
# stays NOT_RUN until the owner-PC run.
function Test-ForbiddenProbeTransport($Text) {
  $sqLocal = [string][char]39
  $dqLocal = [string][char]34
  $quoteClass = '[' + $sqLocal + $dqLocal + ']'
  $commandQuoted = '(?i)' + $quoteClass +
    '\s*-Comm' + 'and\s*' + $quoteClass
  $commandBare = '(?i)(?<![A-Za-z0-9_-])-Comm' +
    'and(?![A-Za-z0-9_-])'
  $joinSemicolon = '(?i)-jo' + 'in\s*' + $quoteClass +
    '\s*;\s*' + $quoteClass
  return (($Text -match $commandQuoted) -or
    ($Text -match $commandBare) -or
    ($Text -match $joinSemicolon))
}
function Test-ProbeHereStringLiteral($Text) {
  $assignNeedle = '$probeScript = ' + '@' + "'"
  $invokeNeedle = '& $expectedPath ' + "'__shim_probe__'"
  return ($Text.Contains($assignNeedle) -and
    $Text.Contains($invokeNeedle))
}
Add-StaticCheck "probe_encoded_command_transport" `
  ($selfText.Contains(
     ('"-EncodedCommand", ' + '$probeEncoded')) -and
   $selfText.Contains(
     ('[System.Text.Encoding]::Unicode.GetBytes' +
      '($probeScript)')) -and
   -not $selfText.Contains(('$probe' + 'Parts')) -and
   -not (Test-ForbiddenProbeTransport $selfText))
$sq = [string][char]39
$commandVariants = @(
  ($sq + '-Comm' + 'and' + $sq),
  ($dq + '-Comm' + 'and' + $dq),
  ($sq + ' -Comm' + 'and ' + $sq),
  ($dq + '  -Comm' + 'and  ' + $dq),
  (' -Comm' + 'and '),
  ("`t-Comm" + "and`t"))
$commandVariantsCaught = @($commandVariants |
  Where-Object { Test-ForbiddenProbeTransport $_ }).Count
Add-StaticCheck "probe_command_quote_space_variants" `
  ($commandVariants.Count -eq 6 -and
   $commandVariantsCaught -eq 6)
$joinVariants = @(
  ('-jo' + 'in ' + $sq + ';' + $sq),
  ('-jo' + 'in ' + $dq + '; ' + $dq),
  ('-jo' + 'in ' + $sq + ' ; ' + $sq),
  ('-jo' + 'in  ' + $dq + '  ;  ' + $dq),
  ('-jo' + 'in' + $sq + '; ' + $sq),
  ('-jo' + 'in ' + $dq + ' ;' + $dq),
  ('-jo' + 'in   ' + $sq + '  ;' + $sq),
  ('-jo' + 'in ' + $dq + ';  ' + $dq))
$joinVariantsCaught = @($joinVariants |
  Where-Object { Test-ForbiddenProbeTransport $_ }).Count
Add-StaticCheck "probe_join_quote_space_variants" `
  ($joinVariants.Count -eq 8 -and
   $joinVariantsCaught -eq 8)
Add-StaticCheck "probe_getextension_contiguous" `
  ($selfText.Contains(('GetExtension(' + '$expectedPath)')) -and
   $selfText.Contains(('GetExtension(' + '$resolved)')) -and
   -not $selfText.Contains(('GetExtension(' + ';')))
$probeSample = ('$x = [System.IO.Path]::GetExtension($y); ' +
  'Write-Output ''a b'' ' + $CnName)
$probeSampleEncoded = [System.Convert]::ToBase64String(
  [System.Text.Encoding]::Unicode.GetBytes($probeSample))
$probeSampleDecoded = [System.Text.Encoding]::Unicode.GetString(
  [System.Convert]::FromBase64String($probeSampleEncoded))
Add-StaticCheck "probe_encoded_roundtrip_executed" `
  ($probeSampleDecoded -eq $probeSample -and
   $probeSampleEncoded -match '^[A-Za-z0-9+/=]+$' -and
   -not $probeSampleEncoded.Contains(' ') -and
   -not $probeSampleEncoded.Contains(';') -and
   -not $probeSampleEncoded.Contains('"'))
# Here-string needles are concatenated inside the helper
# so this check cannot satisfy itself: deleting the real
# probe assignment, or turning it into a double-quoted
# here-string, must make the executed check fail. Both
# negative controls are executed here on mutated copies.
$probeAssignNeedle = '$probeScript = ' + '@' + "'"
Add-StaticCheck "probe_here_string_single_literal" `
  (Test-ProbeHereStringLiteral $selfText)
$probeDeletedText = $selfText.Replace($probeAssignNeedle, '')
Add-StaticCheck "probe_here_string_deleted_negative" `
  (-not (Test-ProbeHereStringLiteral $probeDeletedText))
$probeDoubleQuotedText = $selfText.Replace(
  $probeAssignNeedle, ('$probeScript = ' + '@' + $dq))
Add-StaticCheck "probe_here_string_double_quoted_negative" `
  (-not (Test-ProbeHereStringLiteral $probeDoubleQuotedText))
# Encoding pair, executed as index order over the
# extracted probe text: UTF-8 console output encoding is
# set and verified (65001, exit 7, explicit marker)
# before any output or resolution, and the parent decode
# needle is present. Needles are concatenated so a
# deleted probe encoding block cannot self-match.
$probeStartIdx = $selfText.IndexOf($probeAssignNeedle)
$probeText = ''
if ($probeStartIdx -ge 0) {
  $probeEndIdx = $selfText.IndexOf("`n'@", $probeStartIdx)
  if ($probeEndIdx -gt $probeStartIdx) {
    $probeText = $selfText.Substring(
      $probeStartIdx, $probeEndIdx - $probeStartIdx)
  }
}
$encodingNeedle = '[Console]::Output' +
  'Encoding = [System.Text.Encoding]::UTF8'
$encodingIdx = $probeText.IndexOf($encodingNeedle)
$probeResolveIdx = $probeText.IndexOf(
  'Get-Command docker -All')
$probeOutputIdx = $probeText.IndexOf('Write-Output')
Add-StaticCheck "probe_output_encoding_utf8_first" `
  ($probeText -ne '' -and $encodingIdx -ge 0 -and
   $encodingIdx -lt $probeResolveIdx -and
   $encodingIdx -lt $probeOutputIdx -and
   $probeText.Contains('CodePage -ne ' + '65001') -and
   $probeText.Contains(
     'shim_probe_output_encoding_' + 'utf8_failed') -and
   $probeText.Contains('exit ' + '7') -and
   $probeText.IndexOf('exit ' + '7') -lt $probeResolveIdx -and
   $selfText.Contains(
     '$utf8.GetString($Handle.OutStream' + '.ToArray())'))
# Byte-level UTF-8 roundtrip of a Chinese-plus-space path
# sample, executed here. This proves only the encoding
# roundtrip, never a child-process run; the PS5.1 probe
# success path stays NOT_RUN until the owner-PC run.
$utf8PathSample = 'C:\Users\' + $CnName +
  ' profile\shim\docker.cmd'
$utf8PathBytes = [System.Text.Encoding]::UTF8.GetBytes(
  $utf8PathSample)
$utf8PathDecoded = [System.Text.Encoding]::UTF8.GetString(
  $utf8PathBytes)
Add-StaticCheck "probe_utf8_chinese_space_path_roundtrip" `
  ($utf8PathDecoded -eq $utf8PathSample -and
   $utf8PathSample.Contains(' ') -and
   $utf8PathBytes.Length -gt $utf8PathSample.Length)
# Log name carries a GUID; the old second-resolution-only
# name must be gone from the main script.
Add-StaticCheck "main_log_name_guid_unique" `
  ($mainText.Contains('[System.Guid]::NewGuid()') -and
   -not $mainText.Contains(
     '("business-db-readonly-" + $Stamp + ".log")'))
# Alembic allow-set contract in the main script: all three
# allowed versions, cumulative 0010/0011 tables/columns,
# unknown-version and narrowing rejection tokens, expanded
# discovery table list, and no stale single-version default.
# Folded in (static total stays 52): the owner-PC 8d24f7e
# row-construction regression. The synthetic assign-then-
# filter below is EXECUTED here: a comma-returned row array
# assigned to a variable, then filtered element by element,
# must drop exactly the designated row and keep the rest.
# Source needles are concatenated so this check cannot
# match its own text: the direct-pipe forms must be absent,
# the assign-then-filter forms and the three full specific
# reason substrings must be present in the scenarios.
function Get-SyntheticDiscoverRows {
  return ,@("TABLE|quant2_funds",
    "COLUMN|quant2_fund_holdings|market",
    "COLUMN|quant2_fund_holdings|exchange")
}
$syntheticAll = Get-SyntheticDiscoverRows
$syntheticFiltered = @($syntheticAll |
  Where-Object {
    $_ -ne "COLUMN|quant2_fund_holdings|market" })
$constructionOk = (
  $syntheticAll.Count -eq 3 -and
  $syntheticFiltered.Count -eq 2 -and
  $syntheticFiltered -contains "TABLE|quant2_funds" -and
  $syntheticFiltered -contains
    "COLUMN|quant2_fund_holdings|exchange" -and
  -not ($syntheticFiltered -contains
    "COLUMN|quant2_fund_holdings|market") -and
  -not $selfText.Contains(
    ('@(Get-DiscoverRows' + '0010 |')) -and
  -not $selfText.Contains(
    ('@(Get-DiscoverRows' + '0011 |')) -and
  $selfText.Contains(
    ('$rows0010All = ' + 'Get-DiscoverRows0010')) -and
  $selfText.Contains(
    ('$rows0011All = ' + 'Get-DiscoverRows0011')) -and
  $selfText.Contains(
    ('$rows0011AllCol = ' + 'Get-DiscoverRows0011')) -and
  $selfText.Contains(
    ('missing_version_contract_columns=' +
     'quant2_fund_holdings.market ' +
     'alembic=0010_quant2_s023d')) -and
  $selfText.Contains(
    ('missing_version_contract_tables=' +
     'quant2_news_fund_impacts ' +
     'alembic=0011_quant2_s023e')) -and
  $selfText.Contains(
    ('missing_version_contract_columns=' +
     'quant2_news_items.ingestion_mode ' +
     'alembic=0011_quant2_s023e')))
Add-StaticCheck "main_alembic_allowed_set_contract" `
  ($mainText.Contains("0009_quant2_s023") -and
   $mainText.Contains("0010_quant2_s023d") -and
   $mainText.Contains("0011_quant2_s023e") -and
   $mainText.Contains("quant2_news_fund_impacts") -and
   $mainText.Contains("available_at_basis") -and
   $mainText.Contains("ingestion_mode") -and
   $mainText.Contains("raw_security_code") -and
   $mainText.Contains("security_id") -and
   $mainText.Contains("retry_count") -and
   $mainText.Contains("failure_reason") -and
   $mainText.Contains("intensity") -and
   $mainText.Contains("allowed_alembic_set=") -and
   $mainText.Contains(
     "expected_alembic_not_in_allowed_set") -and
   $mainText.Contains("missing_version_contract_tables=") -and
   $mainText.Contains(
     "missing_version_contract_columns=") -and
   $mainText.Contains("'quant2_news_fund_impacts'") -and
   $mainText.Contains("'quant2_news_fetch_runs'") -and
   $mainText.Contains("'quant2_news_events'") -and
   $mainText.Contains('if ($versionContract.Tables)') -and
   $constructionOk -and
   -not $mainText.Contains(
     ('ExpectedAlembic = ' + '"0009_quant2_s023"')))
$entryPath = Join-Path $PSScriptRoot `
  "D02-B-C02-W1-Acceptance-Entry.ps1"
if (Test-Path -LiteralPath $entryPath) {
  $entryText = Get-Content -LiteralPath $entryPath -Raw
  Add-StaticCheck "entry_gated_pass_marker" `
    ($entryText.Contains("W1_ENTRY_PASS") -and
     $entryText.Contains("W1_ENTRY_FAIL") -and
     $entryText.Contains("SELFTEST_RESULT=PASS") -and
     $entryText.Contains("D02BC02_DOCKER_POSTGRESQL_PREFLIGHT_PASS"))
  Add-StaticCheck "entry_scenario_static_lock_34_52" `
    ($entryText.Contains("selftest scenarios exactly 34") -and
     $entryText.Contains("selftest passed exactly 34") -and
     $entryText.Contains("selftest static_checks exactly 52") -and
     $entryText.Contains(
       "selftest scenario name set exactly locked 34") -and
     $entryText.Contains("unique_correct") -and
     $entryText.Contains("alembic_0011_complete") -and
     $entryText.Contains("log_unique_rapid_concurrent"))
} else {
  Add-StaticCheck "entry_gated_pass_marker" $false
  Add-StaticCheck "entry_scenario_static_lock_34_52" $false
}
Write-Host ("automatic_variable_static_check " +
  $(if ($script:StaticFailCount -eq 0) { "PASS" } else { "FAIL" }) +
  " static_checks=" + $script:StaticCount +
  " static_failed=" + $script:StaticFailCount)

Write-Host ("work_root=" + $WorkRoot)
if ($script:ScenarioCount -gt 0 -and
    $script:FailCount -eq 0 -and
    $script:PassCount -eq $script:ScenarioCount -and
    $script:StaticFailCount -eq 0) {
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
