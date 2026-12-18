# D01.2-R4.1.1 Docker PostgreSQL acceptance (owner PC, PowerShell 5.1)
# DOCKER_POSTGRESQL_GATE=BLOCKED until this script is run on the owner
# PC and the log is returned. Embedded pgserver results do NOT
# substitute for real Docker PostgreSQL acceptance.
#
# Safety contract:
# - The existing business database is only backed up and read. It is
#   never deleted, downgraded, or migrated by this script.
# - WARNING: the api service may run Alembic on startup. This script
#   never starts a candidate api service against the business DB.
#   Candidate code runs in a one-off isolated container against a
#   uniquely named temporary acceptance database only.
# - Every native command exit code is checked immediately; any
#   failure stops the script (no PASS is printed afterwards).
# - Passwords are read from the project .env into memory only and are
#   never printed or written to the log.
param(
  [string]$ProjectDir = (Join-Path $env:USERPROFILE "lianghua-s023-review"),
  [string]$ComposeProject = "lianghua-s023",
  [string[]]$ComposeFiles = @("docker-compose.yml", "compose.s023.local.yml"),
  [string]$DbService = "db",
  [string]$ApiService = "api",
  [string]$ApiBase = "http://localhost:18000",
  [string]$ExpectedDbName = ""
)
$ErrorActionPreference = "Stop"
Set-Location $ProjectDir
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Log = Join-Path $ProjectDir ("d012-r411-docker-acceptance-" + $Stamp + ".log")
$Rand = Get-Random -Minimum 1000 -Maximum 9999
$TestDb = "r411_accept_" + (Get-Date -Format "yyyyMMddHHmmss") + "_" + $Rand
$RestoreDb = $TestDb + "_restore"
$CandidateImage = "lianghua-r411-candidate:" + $Stamp
$TestImage = "lianghua-r411-candidate-test:" + $Stamp
$script:CreatedDbs = @()

function Log-Line($Text) { $Text | Tee-Object -FilePath $Log -Append }
function Invoke-Native($Name, [scriptblock]$Body) {
  Log-Line ("=== " + $Name + " ===")
  & $Body 2>&1 | Tee-Object -FilePath $Log -Append
  $code = $LASTEXITCODE
  Log-Line ("exit=" + $code)
  if ($code -ne 0) { throw ("STEP FAILED: " + $Name + " exit=" + $code) }
}
function Compose-Args {
  $a = @("compose", "-p", $ComposeProject)
  foreach ($f in $ComposeFiles) { $a += @("-f", $f) }
  return $a
}
function Invoke-Compose($Name, [string[]]$Rest) {
  $a = Compose-Args
  Invoke-Native $Name { & docker @a @Rest }
}
function Db-Sql($Sql) {
  $a = Compose-Args
  & docker @a exec -T $DbService sh -c ('psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "' + $Sql + '"')
  if ($LASTEXITCODE -ne 0) { throw ("db sql failed exit=" + $LASTEXITCODE) }
}
function Admin-Sql($Sql) {
  $a = Compose-Args
  & docker @a exec -T $DbService sh -c ('psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres -tAc "' + $Sql + '"')
  if ($LASTEXITCODE -ne 0) { throw ("admin sql failed exit=" + $LASTEXITCODE) }
}

try {
  foreach ($f in $ComposeFiles) {
    if (-not (Test-Path (Join-Path $ProjectDir $f))) {
      throw ("compose file not found: " + $f)
    }
  }
  if (-not (Test-Path (Join-Path $ProjectDir ".env"))) {
    throw ".env not found in ProjectDir"
  }
  # Read credentials into memory only (never logged).
  $envMap = @{}
  foreach ($line in Get-Content (Join-Path $ProjectDir ".env")) {
    if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$') {
      $envMap[$Matches[1]] = $Matches[2].Trim('"').Trim("'")
    }
  }
  foreach ($k in @("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")) {
    if (-not $envMap.ContainsKey($k) -or -not $envMap[$k]) {
      throw ("missing " + $k + " in .env")
    }
  }
  if ($ExpectedDbName -and $ExpectedDbName -ne $envMap["POSTGRES_DB"]) {
    throw "ExpectedDbName does not match .env POSTGRES_DB; stopping"
  }
  Log-Line ("project=" + $ProjectDir + " compose_project=" + $ComposeProject)
  Log-Line ("business_db=" + $envMap["POSTGRES_DB"] + " test_db=" + $TestDb)

  Invoke-Compose "1 compose ps" @("ps")
  Invoke-Native "2 db identity and version" {
    Db-Sql "select current_database(), current_user, version()"
  }
  $actualDb = (Db-Sql "select current_database()").Trim()
  if ($actualDb -ne $envMap["POSTGRES_DB"]) {
    throw ("database identity mismatch: container=" + $actualDb)
  }
  Log-Line "database identity confirmed"

  $backupName = "backup-r411-" + $Stamp + ".dump"
  Invoke-Native "3 backup business db (read-only dump)" {
    $a = Compose-Args
    & docker @a exec -T $DbService sh -c ('pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/' + $backupName)
    if ($LASTEXITCODE -ne 0) { throw "pg_dump failed" }
    & docker @a cp ($DbService + ":/tmp/" + $backupName) (".\" + $backupName)
    if ($LASTEXITCODE -ne 0) { throw "docker cp backup failed" }
  }
  $backupFile = Get-Item (Join-Path $ProjectDir $backupName)
  if ($backupFile.Length -le 0) { throw "backup is empty" }
  $backupHash = (Get-FileHash $backupFile.FullName -Algorithm SHA256).Hash
  Log-Line ("backup_bytes=" + $backupFile.Length + " backup_sha256=" + $backupHash)

  Invoke-Native "4 build isolated candidate image" {
    docker build -t $CandidateImage (Join-Path $ProjectDir "backend")
  }
  # Container code must hash-match the code under acceptance.
  $keyFiles = @(
    "app/quant2/services/calendar_service.py",
    "app/quant2/api/calendar_routes.py",
    "app/quant2/api/news_routes.py",
    "app/models.py",
    "alembic/versions/0015_quant2_d012_r411_authority_version_identity.py"
  )
  foreach ($rel in $keyFiles) {
    $hostPath = Join-Path $ProjectDir ("backend/" + $rel)
    $hostHash = (Get-FileHash $hostPath -Algorithm SHA256).Hash.ToLower()
    $containerHash = (& docker run --rm $CandidateImage sha256sum ("/app/" + $rel)).Split(" ")[0].Trim().ToLower()
    if ($LASTEXITCODE -ne 0) { throw ("container hash failed: " + $rel) }
    Log-Line ("code_hash " + $rel + " host=" + $hostHash + " container=" + $containerHash)
    if ($hostHash -ne $containerHash) {
      throw ("candidate image code mismatch: " + $rel)
    }
  }

  Invoke-Native "5 create unique isolated acceptance databases" {
    Admin-Sql ("CREATE DATABASE " + $TestDb)
    $script:CreatedDbs += $TestDb
    Admin-Sql ("CREATE DATABASE " + $RestoreDb)
    $script:CreatedDbs += $RestoreDb
  }
  $dbHost = $DbService
  $testUrl = "postgresql+psycopg://" + $envMap["POSTGRES_USER"] + ":" +
    [uri]::EscapeDataString($envMap["POSTGRES_PASSWORD"]) + "@" +
    $dbHost + ":5432/" + $TestDb
  # Candidate container joins the compose network of the db container.
  $a = Compose-Args
  $dbContainer = (& docker @a ps -q $DbService).Trim()
  if ($LASTEXITCODE -ne 0 -or -not $dbContainer) { throw "db container not found" }
  $network = (& docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}' $dbContainer).Trim()
  if ($LASTEXITCODE -ne 0 -or -not $network) { throw "compose network not found" }
  Log-Line ("compose_network=" + $network + " db_container=" + $dbContainer)

  function Invoke-Candidate($Name, [string[]]$Cmd, [hashtable]$ExtraEnv) {
    $runArgs = @("run", "--rm", "--network", $network,
                 "-e", ("DATABASE_URL=" + $testUrl))
    if ($ExtraEnv) {
      foreach ($k in $ExtraEnv.Keys) { $runArgs += @("-e", ($k + "=" + $ExtraEnv[$k])) }
    }
    $runArgs += $CandidateImage
    $runArgs += $Cmd
    Invoke-Native $Name { & docker @runArgs }
  }

  Invoke-Candidate "6 alembic upgrade 0012 then head (isolated db)" `
    @("sh", "-c", "python -m alembic upgrade 0012_quant2_d01 && python -m alembic upgrade head && python -m alembic current && python -m alembic heads && python -m alembic check") $null
  Invoke-Native "7 unique constraints present (isolated db)" {
    $a = Compose-Args
    & docker @a exec -T $DbService sh -c ('psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d ' + $TestDb + ' -tAc "select conname from pg_constraint where contype=''u'' and conname like ''uq_q2_%'' order by conname"')
    if ($LASTEXITCODE -ne 0) { throw "constraint query failed" }
  }
  Invoke-Candidate "8 alembic downgrade 0012 and re-upgrade (isolated only)" `
    @("sh", "-c", "python -m alembic downgrade 0012_quant2_d01 && python -m alembic upgrade head && python -m alembic check") $null

  # Test image: candidate + pytest/httpx only; tests mounted read-only.
  $tmpDockerfile = Join-Path $env:TEMP ("r411-test-" + $Stamp + ".Dockerfile")
  Set-Content -Path $tmpDockerfile -Encoding ASCII -Value @(
    ("FROM " + $CandidateImage),
    "RUN pip install --no-cache-dir pytest==9.0.2 httpx==0.28.1"
  )
  Invoke-Native "9 build candidate test image and check pytest" {
    docker build -t $TestImage -f $tmpDockerfile $ProjectDir
    if ($LASTEXITCODE -ne 0) { throw "test image build failed" }
    docker run --rm $TestImage python -m pytest --version
  }
  $testsMount = (Join-Path $ProjectDir "backend/tests") + ":/app/tests:ro"
  Invoke-Native "10 PG concurrency + authority + A-B-A tests (isolated db)" {
    docker run --rm --network $network `
      -e ("DATABASE_URL=" + $testUrl) `
      -e ("R411_TEST_PG_URL=" + $testUrl) `
      -e ("R41_TEST_PG_URL=" + $testUrl) `
      -v $testsMount $TestImage `
      python -m pytest tests/test_quant2_d012_r411.py tests/test_quant2_d012_r4.py -q -k "pg or bse or aba or authority or admission"
  }

  Invoke-Native "11 restore backup into isolated restore db and verify" {
    $a = Compose-Args
    & docker @a cp (".\" + $backupName) ($DbService + ":/tmp/" + $backupName)
    if ($LASTEXITCODE -ne 0) { throw "cp backup into db failed" }
    & docker @a exec -T $DbService sh -c ('pg_restore -U "$POSTGRES_USER" -d ' + $RestoreDb + ' --no-owner /tmp/' + $backupName)
    if ($LASTEXITCODE -ne 0) { throw "pg_restore failed" }
    & docker @a exec -T $DbService sh -c ('psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d ' + $RestoreDb + ' -tAc "select count(*) from users"')
    if ($LASTEXITCODE -ne 0) { throw "restore verify query failed" }
  }
  Invoke-Native "12 business data integrity counts (read-only)" {
    Db-Sql "select (select count(*) from users),(select count(*) from quant2_calendar_snapshots),(select count(*) from quant2_trading_calendar)"
  }
  Invoke-Native "13 existing api health and ready" {
    Invoke-RestMethod ($ApiBase + "/health")
    Invoke-RestMethod ($ApiBase + "/ready")
  }
  $idle = (Db-Sql "select count(*) from pg_stat_activity where state = 'idle in transaction'").Trim()
  Log-Line ("idle_in_transaction=" + $idle)
  if ([int]$idle -ne 0) { throw "idle in transaction sessions present" }

  Log-Line "DOCKER_POSTGRESQL_ACCEPTANCE_DONE"
  Log-Line ("log=" + $Log)
}
finally {
  # Drop ONLY the uniquely named temporary databases created above.
  foreach ($dbName in $script:CreatedDbs) {
    if ($dbName -match '^r411_accept_[0-9]+_[0-9]+(_restore)?$') {
      try { Admin-Sql ("DROP DATABASE IF EXISTS " + $dbName + " WITH (FORCE)") }
      catch { Write-Warning ("cleanup failed for " + $dbName) }
    }
  }
}
