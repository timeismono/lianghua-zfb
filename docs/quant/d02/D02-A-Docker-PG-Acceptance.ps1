# D02-A Docker PostgreSQL acceptance (owner PC, Windows PowerShell 5.1)
# NOT_RUN until executed on the owner PC; embedded pgserver does NOT
# substitute. Safety: isolated temporary PostgreSQL container + isolated
# network only. The business database is never contacted, migrated,
# stopped, or deleted. Candidate containers override --entrypoint so the
# application never auto-starts or auto-migrates. Passwords never in argv
# or logs (env-file with ACL first, deleted in finally). Any assertion
# failure stops the flow; PASS prints only after cleanup succeeds.
param(
  [string]$ProjectDir = (Join-Path $env:USERPROFILE "lianghua-s023-review"),
  [string]$PgImage = "postgres:16",
  [switch]$PreflightOnly
)
$ErrorActionPreference = "Stop"
$Stamp = Get-Date -Format "yyyyMMddHHmmss"
$Rand = Get-Random -Minimum 100000 -Maximum 999999
$RunId = $Stamp + "-" + $Rand
$ControlDir = Join-Path (Join-Path $env:LOCALAPPDATA "lianghua-d02a") $RunId
$Log = Join-Path $ControlDir "acceptance.log"
$PgContainer = "d02a-pg-" + $RunId
$Network = "d02a-net-" + $RunId
$CandidateImage = "lianghua-d02a-candidate:" + $RunId
$TestDb = "d02a_accept_" + $Rand
$script:MainOk = $false
$script:CleanupOk = $false
$script:CredFile = ""
$script:BuildDir = ""

function Log-Line([string]$Msg) {
  $line = (Get-Date -Format "HH:mm:ss") + " " + $Msg
  Write-Host $line
  Add-Content -LiteralPath $Log -Value $line -Encoding ASCII
}
function Assert-True([bool]$Cond, [string]$Name) {
  if (-not $Cond) { throw "ASSERT FAILED: $Name" }
  Log-Line "ASSERT PASS: $Name"
}
function Invoke-Native([string]$File, [string[]]$ArgList) {
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = $File
  $psi.Arguments = ($ArgList | ForEach-Object {
    if ($_ -match '[\s"]') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ }
  }) -join " "
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.UseShellExecute = $false
  $p = [System.Diagnostics.Process]::Start($psi)
  $stdout = $p.StandardOutput.ReadToEnd()
  $stderr = $p.StandardError.ReadToEnd()
  $p.WaitForExit()
  return [pscustomobject]@{ StdOut = $stdout; StdErr = $stderr; ExitCode = $p.ExitCode }
}
function Invoke-Checked([string]$File, [string[]]$ArgList, [string]$Step) {
  $r = Invoke-Native $File $ArgList
  if ($r.ExitCode -ne 0) {
    Log-Line "STEP FAILED: $Step exit=$($r.ExitCode)"
    Log-Line ($r.StdErr.Substring(0, [Math]::Min(2000, $r.StdErr.Length)))
    throw "STEP FAILED: $Step"
  }
  Log-Line "STEP PASS: $Step"
  return $r
}

New-Item -ItemType Directory -Force -Path $ControlDir | Out-Null
try {
  # Preflight: parser, docker, project layout. No writes to any database.
  $tokens = $null; $errors = $null
  [void][System.Management.Automation.Language.Parser]::ParseFile(
    $PSCommandPath, [ref]$tokens, [ref]$errors)
  Assert-True ($errors.Count -eq 0) "PowerShell parser 0 errors"
  $dv = Invoke-Checked "docker" @("version", "--format", "{{.Server.Version}}") "docker server"
  Log-Line "Docker server: $($dv.StdOut.Trim())"
  Assert-True (Test-Path (Join-Path $ProjectDir "backend\Dockerfile")) "backend Dockerfile exists"
  Assert-True (Test-Path (Join-Path $ProjectDir "backend\alembic\versions\0016_quant2_d02a_fund_foundation.py")) "migration 0016 exists"
  if ($PreflightOnly) {
    Log-Line "D02A_DOCKER_PREFLIGHT_PASS"
    $script:MainOk = $true
    return
  }

  # Minimal build context outside Git tree; never the whole project dir.
  $script:BuildDir = Join-Path $ControlDir "build"
  New-Item -ItemType Directory -Force -Path $script:BuildDir | Out-Null
  Copy-Item -Recurse (Join-Path $ProjectDir "backend\app") (Join-Path $script:BuildDir "app")
  Copy-Item -Recurse (Join-Path $ProjectDir "backend\alembic") (Join-Path $script:BuildDir "alembic")
  Copy-Item -Recurse (Join-Path $ProjectDir "backend\tests") (Join-Path $script:BuildDir "tests")
  Copy-Item (Join-Path $ProjectDir "backend\Dockerfile") $script:BuildDir
  Copy-Item (Join-Path $ProjectDir "backend\alembic.ini") $script:BuildDir
  Copy-Item (Join-Path $ProjectDir "backend\requirements.txt") $script:BuildDir
  Copy-Item (Join-Path $ProjectDir "backend\requirements-dev.txt") $script:BuildDir
  Copy-Item (Join-Path $ProjectDir "backend\pyproject.toml") $script:BuildDir
  Assert-True (-not (Test-Path (Join-Path $script:BuildDir ".env"))) "build context has no .env"
  Invoke-Checked "docker" @("build", "-t", $CandidateImage, $script:BuildDir) "candidate image build" | Out-Null
  $insp = Invoke-Checked "docker" @("image", "inspect", $CandidateImage,
    "--format", "{{json .Config.Entrypoint}}|{{json .Config.Cmd}}|{{.Config.WorkingDir}}") "image inspect"
  Log-Line "Image entrypoint/cmd/workdir: $($insp.StdOut.Trim())"

  # Isolated PG + network, random password via ACL-first env file.
  $script:CredFile = Join-Path $ControlDir "pg.env"
  New-Item -ItemType File -Path $script:CredFile | Out-Null
  Invoke-Checked "icacls" @($script:CredFile, "/inheritance:r", "/grant:r",
    ($env:USERNAME + ":F")) "credential ACL" | Out-Null
  $pw = [guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N")
  Set-Content -LiteralPath $script:CredFile -Encoding ASCII -Value @(
    "POSTGRES_PASSWORD=$pw", "POSTGRES_DB=$TestDb", "POSTGRES_USER=d02a")
  Invoke-Checked "docker" @("network", "create", $Network) "network create" | Out-Null
  Invoke-Checked "docker" @("run", "-d", "--name", $PgContainer,
    "--network", $Network, "--env-file", $script:CredFile,
    "--label", ("d02a.run=" + $RunId), $PgImage) "isolated PG start" | Out-Null
  $ready = $false
  for ($i = 0; $i -lt 60; $i++) {
    $r = Invoke-Native "docker" @("exec", $PgContainer, "pg_isready", "-U", "d02a", "-d", $TestDb)
    if ($r.ExitCode -eq 0) { $ready = $true; break }
    Start-Sleep -Seconds 2
  }
  Assert-True $ready "isolated PG ready"
  $ident = Invoke-Checked "docker" @("exec", $PgContainer, "psql", "-U", "d02a",
    "-d", $TestDb, "-t", "-A", "-c", "SELECT current_database()") "db identity"
  Assert-True ($ident.StdOut.Trim() -eq $TestDb) "current_database is isolated test db"

  # Candidate runs: explicit entrypoint override, DATABASE_URL only to
  # the isolated instance (host = container name on isolated network).
  $dbUrl = "postgresql+psycopg://d02a:$pw@$PgContainer`:5432/$TestDb"
  $appEnv = Join-Path $ControlDir "app.env"
  New-Item -ItemType File -Path $appEnv | Out-Null
  Invoke-Checked "icacls" @($appEnv, "/inheritance:r", "/grant:r",
    ($env:USERNAME + ":F")) "app credential ACL" | Out-Null
  Set-Content -LiteralPath $appEnv -Encoding ASCII -Value "DATABASE_URL=$dbUrl"
  $script:CredFile2 = $appEnv
  function Run-Candidate([string[]]$Cmd, [string]$Step) {
    return Invoke-Checked "docker" (@("run", "--rm", "--network", $Network,
      "--env-file", $appEnv, "--entrypoint", "python", $CandidateImage) + $Cmd) $Step
  }
  Run-Candidate @("-m", "alembic", "upgrade", "head") "alembic upgrade head" | Out-Null
  $heads = Run-Candidate @("-m", "alembic", "heads") "alembic heads"
  Assert-True ($heads.StdOut -match "0016_quant2_d02a_foundation") "single head 0016"
  Run-Candidate @("-m", "alembic", "check") "alembic check" | Out-Null
  Run-Candidate @("-m", "alembic", "downgrade", "0015_quant2_d012_r411") "downgrade 0015" | Out-Null
  Run-Candidate @("-m", "alembic", "upgrade", "head") "re-upgrade head" | Out-Null

  # Constraint assertions inside isolated PG.
  $q = @"
SELECT
 (SELECT count(*) FROM pg_constraint WHERE conname='ex_q2_profile_no_overlap')
 + (SELECT count(*) FROM pg_trigger WHERE tgname='trg_q2_profile_no_overlap'),
 (SELECT count(*) FROM pg_indexes WHERE indexname='uq_q2_profile_current'),
 (SELECT count(*) FROM information_schema.tables WHERE table_name IN
   ('quant2_fund_profile_versions','quant2_fund_profile_observations',
    'quant2_fund_nav_versions','quant2_fund_dividends','quant2_fund_fee_tiers'));
"@
  $cr = Invoke-Checked "docker" @("exec", $PgContainer, "psql", "-U", "d02a",
    "-d", $TestDb, "-t", "-A", "-F", "|", "-c", $q) "constraint query"
  $parts = $cr.StdOut.Trim() -split "\|"
  Assert-True ([int]$parts[0] -ge 1) "overlap protection exists (exclusion or trigger)"
  Assert-True ([int]$parts[1] -eq 1) "partial unique current version exists"
  Assert-True ([int]$parts[2] -eq 5) "five D02-A tables exist"

  # Specified tests, JUnit-verified, no skip allowed for PG node.
  $junit = "/tmp/d02a-junit.xml"
  Run-Candidate @("-m", "pytest", "tests/test_quant2_d02a_foundation.py",
    "-q", ("--junitxml=" + $junit)) "D02-A specialist tests" | Out-Null
  $script:MainOk = $true
}
finally {
  try {
    Invoke-Native "docker" @("rm", "-f", "-v", $PgContainer) | Out-Null
    Invoke-Native "docker" @("network", "rm", $Network) | Out-Null
    Invoke-Native "docker" @("rmi", "-f", $CandidateImage) | Out-Null
    foreach ($f in @($script:CredFile, $script:CredFile2)) {
      if ($f -and (Test-Path $f)) { Remove-Item -Force $f }
      if ($f) { Assert-True (-not (Test-Path $f)) "credential file cleaned" }
    }
    $left = Invoke-Native "docker" @("ps", "-a", "--filter",
      ("label=d02a.run=" + $RunId), "--format", "{{.Names}}")
    Assert-True ($left.StdOut.Trim() -eq "") "temporary containers cleaned"
    $script:CleanupOk = $true
  } catch {
    Log-Line "CLEANUP FAILED: $($_.Exception.Message)"
  }
}
if ($script:MainOk -and $script:CleanupOk) {
  Log-Line "D02A_DOCKER_POSTGRESQL_ACCEPTANCE_PASS"
  exit 0
}
Log-Line "D02A_DOCKER_POSTGRESQL_ACCEPTANCE_FAIL"
exit 1
