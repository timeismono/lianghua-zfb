# D01.2-R4.1.2 Docker PostgreSQL acceptance (owner PC, PowerShell 5.1)
# DOCKER_POSTGRESQL_GATE=BLOCKED / NOT_RUN until run on the owner PC
# and the log is returned. Embedded pgserver does NOT substitute.
#
# Safety contract (R412-01..06):
# - Business DB: backup + read-only checks only. Never deleted,
#   downgraded, or migrated. Candidate app never auto-starts:
#   image ENTRYPOINT/CMD/WORKDIR are inspected and EVERY candidate
#   container run overrides --entrypoint explicitly.
# - Before any migration/test, the candidate proves by a real
#   connection that current_database() is this run's temporary DB.
#   Migration and test connections are verified separately.
# - Passwords never appear in command-line arguments or logs. They
#   travel in a restricted temporary env file deleted in finally.
# - Assertions, not printed SQL: every check throws on mismatch,
#   every native command exit code is checked immediately, any
#   failure stops the acceptance flow. Final PASS prints only after
#   all checks AND cleanup (temp DBs + credential file) succeed.
param(
  [string]$ProjectDir = (Join-Path $env:USERPROFILE "lianghua-s023-review"),
  [string]$ComposeProject = "lianghua-s023",
  [string[]]$ComposeFiles = @("docker-compose.yml", "compose.s023.local.yml"),
  [string]$DbService = "db",
  [string]$ApiBase = "http://localhost:18000",
  [string]$ExpectedDbName = "",
  [string]$ExpectedHead = "0015_quant2_d012_r411"
)
$ErrorActionPreference = "Stop"
Set-Location $ProjectDir
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Log = Join-Path $ProjectDir ("d012-r412-docker-acceptance-" + $Stamp + ".log")
$Rand = Get-Random -Minimum 1000 -Maximum 9999
$TestDb = "r412_accept_" + (Get-Date -Format "yyyyMMddHHmmss") + "_" + $Rand
$RestoreDb = $TestDb + "_restore"
$CandidateImage = "lianghua-r412-candidate:" + $Stamp
$TestImage = "lianghua-r412-candidate-test:" + $Stamp
$script:CreatedDbs = @()
$script:Secret = ""
$script:CredFile = ""
$script:ManifestFile = ""
$script:MainOk = $false
$script:CleanupOk = $false
$script:Failure = ""

function Protect-Text($Text) {
  $t = [string]$Text
  if ($script:Secret) { $t = $t.Replace($script:Secret, "***") }
  $t = $t -replace 'postgresql(\+psycopg)?://[^@\s]+@', 'postgresql://***@'
  $t = $t -replace '(?i)(password|passwd|token|secret)\s*=\s*\S+', '$1=***'
  return $t
}
function Log-Line($Text) { (Protect-Text $Text) | Tee-Object -FilePath $Log -Append }
function Assert-True($Cond, $Name) {
  if (-not $Cond) { throw ("ASSERT FAILED: " + $Name) }
  Log-Line ("ASSERT PASS: " + $Name)
}
function Invoke-Native($Name, [scriptblock]$Body) {
  Log-Line ("=== " + $Name + " ===")
  $out = & $Body 2>&1
  $code = $LASTEXITCODE
  foreach ($line in @($out)) { Log-Line ([string]$line) }
  Log-Line ("exit=" + $code)
  if ($code -ne 0) { throw ("STEP FAILED: " + $Name + " exit=" + $code) }
  return $out
}
function Compose-Args {
  $a = @("compose", "-p", $ComposeProject)
  foreach ($f in $ComposeFiles) { $a += @("-f", $f) }
  return $a
}
function Invoke-Compose($Name, [string[]]$Rest) {
  $a = Compose-Args
  Invoke-Native $Name { & docker @a @Rest } | Out-Null
}
# SQL inside the db container: local socket, container env user, no
# password on any command line. $Db is an explicit database name.
function Db-Sql($Db, $Sql) {
  if ($Db -notmatch '^[A-Za-z0-9_]+$') { throw "unsafe db name" }
  $a = Compose-Args
  $out = & docker @a exec -T $DbService sh -c ('psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d ' + $Db + ' -tAc "' + $Sql + '"') 2>&1
  if ($LASTEXITCODE -ne 0) { throw ("db sql failed db=" + $Db + " exit=" + $LASTEXITCODE + " " + (Protect-Text ($out -join " "))) }
  return (($out | ForEach-Object { [string]$_ }) -join "`n").Trim()
}

try {
  foreach ($f in $ComposeFiles) {
    Assert-True (Test-Path (Join-Path $ProjectDir $f)) ("compose file exists " + $f)
  }
  Assert-True (Test-Path (Join-Path $ProjectDir ".env")) ".env exists"
  Assert-True (Test-Path (Join-Path $ProjectDir "backend/Dockerfile")) "backend Dockerfile exists"
  $envMap = @{}
  foreach ($line in Get-Content (Join-Path $ProjectDir ".env")) {
    if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$') {
      $envMap[$Matches[1]] = $Matches[2].Trim('"').Trim("'")
    }
  }
  foreach ($k in @("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")) {
    Assert-True ($envMap.ContainsKey($k) -and $envMap[$k]) ("env has " + $k)
  }
  $script:Secret = $envMap["POSTGRES_PASSWORD"]
  $BusinessDb = $envMap["POSTGRES_DB"]
  if ($ExpectedDbName) {
    Assert-True ($ExpectedDbName -eq $BusinessDb) "ExpectedDbName matches .env POSTGRES_DB"
  }
  Assert-True ($TestDb -ne $BusinessDb -and $RestoreDb -ne $BusinessDb) "temp dbs differ from business db"
  Log-Line ("project=" + $ProjectDir + " compose_project=" + $ComposeProject)
  Log-Line ("business_db=" + $BusinessDb + " test_db=" + $TestDb + " restore_db=" + $RestoreDb)

  Invoke-Compose "1 compose ps" @("ps")
  $actualDb = Db-Sql $BusinessDb "select current_database()"
  Assert-True ($actualDb -eq $BusinessDb) "business db identity current_database matches .env"
  $pgVersion = Db-Sql $BusinessDb "show server_version"
  Log-Line ("postgres_version=" + $pgVersion)
  Assert-True ($pgVersion -match '^1[5-9]\.') "postgres major version >= 15"

  # ---- candidate source manifest (R412-06) ----
  $manifestRoots = @("backend/app", "backend/alembic/versions", "backend/tests")
  $manifestFiles = @()
  foreach ($root in $manifestRoots) {
    $manifestFiles += Get-ChildItem (Join-Path $ProjectDir $root) -Recurse -File -Filter *.py |
      Where-Object { $_.FullName -notmatch '__pycache__' }
  }
  foreach ($rel in @("backend/Dockerfile", "backend/requirements.txt",
                     "backend/requirements-dev.txt", "backend/alembic.ini",
                     "backend/pyproject.toml", ".env.example")) {
    $p = Join-Path $ProjectDir $rel
    if (Test-Path $p) { $manifestFiles += Get-Item $p }
  }
  $manifestLines = @()
  foreach ($file in ($manifestFiles | Sort-Object FullName)) {
    $rel = $file.FullName.Substring($ProjectDir.Length + 1).Replace("\", "/")
    $h = (Get-FileHash $file.FullName -Algorithm SHA256).Hash.ToLower()
    $manifestLines += ($h + "  " + $rel)
  }
  Assert-True ($manifestLines.Count -ge 50) "candidate manifest covers >=50 source files"
  $script:ManifestFile = Join-Path $env:TEMP ("r412-manifest-" + $Stamp + ".txt")
  Set-Content -Path $script:ManifestFile -Encoding ASCII -Value $manifestLines
  $manifestHash = (Get-FileHash $script:ManifestFile -Algorithm SHA256).Hash.ToLower()
  Log-Line ("manifest_files=" + $manifestLines.Count + " manifest_sha256=" + $manifestHash)

  # ---- backup business DB (read-only) with pre/post counts ----
  $coverTables = @("users", "quant2_funds", "quant2_fund_nav",
    "quant2_fund_holdings", "quant2_news_items", "quant2_news_entity_links",
    "quant2_trading_calendar", "quant2_calendar_snapshots",
    "quant2_calendar_announcements", "alembic_version")
  function Table-Counts($Db) {
    $present = (Db-Sql $Db "select table_name from information_schema.tables where table_schema='public'") -split "`n" |
      ForEach-Object { $_.Trim() }
    $counts = @{}
    foreach ($t in $coverTables) {
      if ($present -contains $t) {
        $counts[$t] = [int64](Db-Sql $Db ("select count(*) from " + $t))
      } else {
        $counts[$t] = $null
        Log-Line ("table_not_present db=" + $Db + " table=" + $t)
      }
    }
    return $counts
  }
  $countsBefore = Table-Counts $BusinessDb
  $bizAlembic = $null
  if ($null -ne $countsBefore["alembic_version"]) {
    $bizAlembic = Db-Sql $BusinessDb "select version_num from alembic_version"
  }
  Log-Line ("business_alembic=" + $bizAlembic)
  $backupName = "backup-r412-" + $Stamp + ".dump"
  Invoke-Native "2 backup business db (read-only pg_dump)" {
    $a = Compose-Args
    & docker @a exec -T $DbService sh -c ('pg_dump -U "$POSTGRES_USER" -d ' + $BusinessDb + ' -Fc -f /tmp/' + $backupName)
    if ($LASTEXITCODE -ne 0) { throw "pg_dump failed" }
    & docker @a cp ($DbService + ":/tmp/" + $backupName) (".\" + $backupName)
    if ($LASTEXITCODE -ne 0) { throw "docker cp backup failed" }
  } | Out-Null
  $countsAfter = Table-Counts $BusinessDb
  $backupFile = Get-Item (Join-Path $ProjectDir $backupName)
  Assert-True ($backupFile.Length -gt 0) "backup file non-empty"
  $backupHash = (Get-FileHash $backupFile.FullName -Algorithm SHA256).Hash.ToLower()
  Log-Line ("backup_bytes=" + $backupFile.Length + " backup_sha256=" + $backupHash)
  $restoreList = Invoke-Native "3 pg_restore --list on backup" {
    $a = Compose-Args
    & docker @a exec -T $DbService sh -c ('pg_restore --list /tmp/' + $backupName)
  }
  Assert-True (($restoreList -join "`n") -match 'TABLE') "pg_restore --list contains TABLE entries"

  # ---- build candidate, inspect entrypoint, verify source ----
  Invoke-Native "4 build isolated candidate image" {
    docker build --label ("r412.manifest.sha256=" + $manifestHash) `
      -t $CandidateImage (Join-Path $ProjectDir "backend")
  } | Out-Null
  $imgJson = (& docker image inspect $CandidateImage) -join "`n"
  Assert-True ($LASTEXITCODE -eq 0) "docker image inspect succeeds"
  $img = ($imgJson | ConvertFrom-Json)[0]
  Log-Line ("image_entrypoint=" + ($img.Config.Entrypoint -join " "))
  Log-Line ("image_cmd=" + ($img.Config.Cmd -join " "))
  Log-Line ("image_workdir=" + $img.Config.WorkingDir)
  Assert-True ($img.Config.Labels.'r412.manifest.sha256' -eq $manifestHash) "image manifest label matches host manifest"
  # Every candidate run below uses --entrypoint explicitly, so the
  # application can never auto-start or auto-migrate anything.

  $a = Compose-Args
  $dbContainer = (& docker @a ps -q $DbService).Trim()
  Assert-True ($LASTEXITCODE -eq 0 -and $dbContainer) "db container found"
  $network = (& docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}' $dbContainer).Trim()
  Assert-True ($LASTEXITCODE -eq 0 -and $network) "compose network found"
  Log-Line ("compose_network=" + $network)

  Invoke-Native "5 create unique isolated acceptance databases" {
    Db-Sql "postgres" ("CREATE DATABASE " + $TestDb) | Out-Null
    $script:CreatedDbs += $TestDb
    Db-Sql "postgres" ("CREATE DATABASE " + $RestoreDb) | Out-Null
    $script:CreatedDbs += $RestoreDb
  } | Out-Null

  # Restricted temporary credential file (env-file), never argv.
  $script:CredFile = Join-Path $env:TEMP ("r412-cred-" + $Stamp + ".env")
  $encPw = [uri]::EscapeDataString($script:Secret)
  $baseUrl = "postgresql+psycopg://" + $envMap["POSTGRES_USER"] + ":" + $encPw +
             "@" + $DbService + ":5432/"
  Set-Content -Path $script:CredFile -Encoding ASCII -Value @(
    ("DATABASE_URL=" + $baseUrl + $TestDb),
    ("MIGRATION_DATABASE_URL=" + $baseUrl + $TestDb),
    ("TEST_DATABASE_URL=" + $baseUrl + $TestDb),
    ("R411_TEST_PG_URL=" + $baseUrl + $TestDb),
    ("R41_TEST_PG_URL=" + $baseUrl + $TestDb)
  )
  & icacls $script:CredFile /inheritance:r /grant:r ($env:USERNAME + ":F") | Out-Null
  Assert-True ($LASTEXITCODE -eq 0) "credential file ACL restricted to current user"

  function Invoke-Candidate($Name, [string]$ShellCmd, [string[]]$Mounts) {
    $runArgs = @("run", "--rm", "--network", $network,
                 "--env-file", $script:CredFile,
                 "--entrypoint", "sh")
    if ($Mounts) { foreach ($m in $Mounts) { $runArgs += @("-v", $m) } }
    $runArgs += @($CandidateImage, "-c", $ShellCmd)
    return Invoke-Native $Name { & docker @runArgs }
  }
  $identityPy = "import os,sqlalchemy as sa; " +
    "u=os.environ[KEY]; e=sa.create_engine(u); " +
    "print(e.connect().execute(sa.text('select current_database()')).scalar())"
  foreach ($pair in @(@("MIGRATION_DATABASE_URL", "migration"),
                      @("TEST_DATABASE_URL", "test"))) {
    $py = $identityPy.Replace("KEY", ("'" + $pair[0] + "'"))
    $out = Invoke-Candidate ("6 " + $pair[1] + " connection identity") `
      ("python -c `"" + $py + "`"") $null
    $seen = (($out | ForEach-Object { [string]$_ }) -join "`n").Trim()
    Assert-True ($seen -eq $TestDb) ($pair[1] + " connection current_database is temp db")
    Assert-True ($seen -ne $BusinessDb) ($pair[1] + " connection is not business db")
  }

  # Host manifest vs image source (app + alembic inside image).
  $verifyPy = "import hashlib,sys; bad=[]; " +
    "lines=open('/manifest.txt').read().splitlines(); checked=0; " +
    "exec(\"for line in lines:\\n h,rel=line.split('  ',1)\\n\" + " +
    "\" if rel.startswith('backend/app/') or rel.startswith('backend/alembic/'):\\n\" + " +
    "\"  p='/app/'+rel[len('backend/'):]\\n\" + " +
    "\"  d=hashlib.sha256(open(p,'rb').read()).hexdigest()\\n\" + " +
    "\"  checked+=1\\n\" + " +
    "\"  bad.append(rel) if d!=h else None\"); " +
    "print('checked',checked,'bad',bad); sys.exit(1 if bad or checked<40 else 0)"
  Invoke-Candidate "7 image source matches host manifest" `
    ("python -c `"" + $verifyPy + "`"") `
    @(($script:ManifestFile + ":/manifest.txt:ro")) | Out-Null
  Log-Line "ASSERT PASS: candidate image source == host manifest subset"

  Invoke-Candidate "8 alembic upgrade 0012 then head (temp db only)" `
    "python -m alembic upgrade 0012_quant2_d01 && python -m alembic upgrade head" $null | Out-Null
  $heads = Invoke-Candidate "9 alembic heads" "python -m alembic heads" $null
  $headLines = @($heads | Where-Object { [string]$_ -match '\S' })
  Assert-True ($headLines.Count -eq 1) "alembic exactly one head"
  Assert-True (($headLines[0] -as [string]) -match [regex]::Escape($ExpectedHead)) "alembic head is expected 0015"
  $current = Invoke-Candidate "10 alembic current" "python -m alembic current" $null
  Assert-True ((($current -join "`n")) -match [regex]::Escape($ExpectedHead)) "alembic current is 0015 in temp db"
  Invoke-Candidate "11 alembic check" "python -m alembic check" $null | Out-Null

  $predCols = Db-Sql $TestDb ("select string_agg(a.attname,',' order by k.ord) " +
    "from pg_constraint c join unnest(c.conkey) with ordinality k(attnum,ord) on true " +
    "join pg_attribute a on a.attrelid=c.conrelid and a.attnum=k.attnum " +
    "where c.conname='uq_q2_cal_snap_predecessor' and c.contype='u'")
  Assert-True ($predCols -eq "predecessor_key") "predecessor_key unique constraint exists"
  $verCols = Db-Sql $TestDb ("select string_agg(a.attname,',' order by k.ord) " +
    "from pg_constraint c join unnest(c.conkey) with ordinality k(attnum,ord) on true " +
    "join pg_attribute a on a.attrelid=c.conrelid and a.attnum=k.attnum " +
    "where c.conname='uq_q2_trading_calendar_version' and c.contype='u'")
  Assert-True ($verCols -eq "source,market,source_record_id,version,available_at,raw_payload_hash,authority_level,verification_status") `
    "calendar version unique constraint fields exact"

  Invoke-Candidate "12 alembic downgrade 0012 re-upgrade (temp only)" `
    "python -m alembic downgrade 0012_quant2_d01 && python -m alembic upgrade head && python -m alembic check" $null | Out-Null

  # Test image + mounted tests hash-verified inside container.
  $tmpDockerfile = Join-Path $env:TEMP ("r412-test-" + $Stamp + ".Dockerfile")
  Set-Content -Path $tmpDockerfile -Encoding ASCII -Value @(
    ("FROM " + $CandidateImage),
    "RUN pip install --no-cache-dir pytest==9.0.2 httpx==0.28.1"
  )
  Invoke-Native "13 build test image, pytest present" {
    docker build -t $TestImage -f $tmpDockerfile $ProjectDir
    if ($LASTEXITCODE -ne 0) { throw "test image build failed" }
    docker run --rm --entrypoint python $TestImage -m pytest --version
  } | Out-Null
  $testsMount = (Join-Path $ProjectDir "backend/tests") + ":/app/tests:ro"
  $testVerifyPy = "import hashlib,sys; bad=[]; checked=0; " +
    "exec(\"for line in open('/manifest.txt').read().splitlines():\\n\" + " +
    "\" h,rel=line.split('  ',1)\\n\" + " +
    "\" if rel.startswith('backend/tests/'):\\n\" + " +
    "\"  p='/app/'+rel[len('backend/'):]\\n\" + " +
    "\"  d=hashlib.sha256(open(p,'rb').read()).hexdigest()\\n\" + " +
    "\"  checked+=1\\n\" + " +
    "\"  bad.append(rel) if d!=h else None\"); " +
    "print('checked',checked,'bad',bad); sys.exit(1 if bad or checked<5 else 0)"
  Invoke-Native "14 mounted tests match host manifest" {
    docker run --rm --entrypoint python `
      -v $testsMount -v ($script:ManifestFile + ":/manifest.txt:ro") `
      $TestImage -c $testVerifyPy
  } | Out-Null

  $pgOut = Invoke-Native "15 PG concurrency/authority/A-B-A specialist tests" {
    docker run --rm --network $network --env-file $script:CredFile `
      --entrypoint python -v $testsMount $TestImage -m pytest `
      tests/test_quant2_d012_r411.py tests/test_quant2_d012_r4.py `
      -q -rs -k "pg or bse or aba or authority or admission"
  }
  $pgText = ($pgOut | ForEach-Object { [string]$_ }) -join "`n"
  Assert-True ($pgText -match '(\d+) passed') "PG specialist tests passed count present"
  $passedN = [int]$Matches[1]
  Assert-True ($passedN -ge 8) "PG specialist at least 8 tests passed (two-connection set)"
  Assert-True ($pgText -notmatch 'skipped') "PG specialist zero skipped"
  Assert-True ($pgText -notmatch 'failed|error') "PG specialist zero failed/error"

  # Restore backup only into isolated restore DB + reconciliation.
  Invoke-Native "16 restore backup into isolated restore db" {
    $a = Compose-Args
    & docker @a exec -T $DbService sh -c ('pg_restore -U "$POSTGRES_USER" -d ' + $RestoreDb + ' --no-owner /tmp/' + $backupName)
    if ($LASTEXITCODE -ne 0) { throw "pg_restore failed" }
  } | Out-Null
  $restoreCounts = Table-Counts $RestoreDb
  foreach ($t in $coverTables) {
    if ($null -eq $countsBefore[$t]) {
      Assert-True ($null -eq $restoreCounts[$t]) ("table absent in both business and restore: " + $t)
    } else {
      Assert-True ($null -ne $restoreCounts[$t]) ("table present in restore: " + $t)
      $lo = [Math]::Min($countsBefore[$t], $countsAfter[$t])
      $hi = [Math]::Max($countsBefore[$t], $countsAfter[$t])
      $rc = $restoreCounts[$t]
      if ($rc -eq $countsBefore[$t]) {
        Log-Line ("reconcile EXACT table=" + $t + " count=" + $rc)
      } elseif ($rc -ge $lo -and $rc -le $hi) {
        Log-Line ("reconcile NORMAL-WRITE-WINDOW table=" + $t +
          " before=" + $countsBefore[$t] + " restored=" + $rc +
          " after=" + $countsAfter[$t] + " (concurrent writes, not corruption)")
      } else {
        throw ("ASSERT FAILED: reconcile count outside write window table=" + $t +
          " before=" + $countsBefore[$t] + " restored=" + $rc +
          " after=" + $countsAfter[$t])
      }
    }
  }
  if ($bizAlembic) {
    $restAlembic = Db-Sql $RestoreDb "select version_num from alembic_version"
    Assert-True ($restAlembic -eq $bizAlembic) "restore alembic version equals business at backup"
  }
  # Append-only digest subset: restored snapshot hashes subset of business.
  if ($null -ne $countsBefore["quant2_calendar_snapshots"]) {
    $bizHashes = (Db-Sql $BusinessDb "select raw_payload_hash from quant2_calendar_snapshots") -split "`n" |
      ForEach-Object { $_.Trim() } | Where-Object { $_ }
    $restHashes = (Db-Sql $RestoreDb "select raw_payload_hash from quant2_calendar_snapshots") -split "`n" |
      ForEach-Object { $_.Trim() } | Where-Object { $_ }
    foreach ($h in $restHashes) {
      Assert-True ($bizHashes -contains $h) "restored snapshot hash subset of business (append-only)"
    }
    Log-Line ("snapshot_hash_subset_checked=" + $restHashes.Count)
  }
  # Schema/constraint reconciliation on restored DB.
  $bizCons = Db-Sql $BusinessDb ("select count(*) from pg_constraint c " +
    "join pg_class t on t.oid=c.conrelid join pg_namespace n on n.oid=t.relnamespace " +
    "where n.nspname='public'")
  $restCons = Db-Sql $RestoreDb ("select count(*) from pg_constraint c " +
    "join pg_class t on t.oid=c.conrelid join pg_namespace n on n.oid=t.relnamespace " +
    "where n.nspname='public'")
  Assert-True ($bizCons -eq $restCons) "restore constraint count equals business"
  $bizTables = Db-Sql $BusinessDb "select count(*) from information_schema.tables where table_schema='public'"
  $restTables = Db-Sql $RestoreDb "select count(*) from information_schema.tables where table_schema='public'"
  Assert-True ($bizTables -eq $restTables) "restore table count equals business"

  Invoke-Native "17 existing api health and ready (read-only GET)" {
    Invoke-RestMethod ($ApiBase + "/health")
    Invoke-RestMethod ($ApiBase + "/ready")
  } | Out-Null
  $idle = [int](Db-Sql $BusinessDb "select count(*) from pg_stat_activity where state='idle in transaction'")
  Log-Line ("idle_in_transaction=" + $idle)
  Assert-True ($idle -eq 0) "no idle in transaction sessions"
  $script:MainOk = $true
}
catch {
  $script:Failure = Protect-Text $_.Exception.Message
  Log-Line ("ACCEPTANCE FAILED: " + $script:Failure)
}
finally {
  $cleanupErrors = @()
  foreach ($dbName in $script:CreatedDbs) {
    if ($dbName -match '^r412_accept_[0-9]+_[0-9]+(_restore)?$') {
      try {
        Db-Sql "postgres" ("DROP DATABASE IF EXISTS " + $dbName + " WITH (FORCE)") | Out-Null
        $left = Db-Sql "postgres" ("select count(*) from pg_database where datname='" + $dbName + "'")
        if ([int]$left -ne 0) { $cleanupErrors += ("temp db still exists " + $dbName) }
        else { Log-Line ("cleanup temp db dropped " + $dbName) }
      } catch { $cleanupErrors += ("cleanup failed " + $dbName + ": " + (Protect-Text $_.Exception.Message)) }
    } else {
      $cleanupErrors += ("refusing to drop unexpected db name " + $dbName)
    }
  }
  foreach ($f in @($script:CredFile, $script:ManifestFile)) {
    if ($f -and (Test-Path $f)) {
      try {
        Remove-Item $f -Force
        if (Test-Path $f) { $cleanupErrors += ("temp file still exists " + $f) }
        else { Log-Line ("cleanup temp file removed " + [IO.Path]::GetFileName($f)) }
      } catch { $cleanupErrors += ("temp file cleanup failed " + $f) }
    }
  }
  if ($cleanupErrors.Count -eq 0) {
    $script:CleanupOk = $true
    Log-Line "ASSERT PASS: temporary databases and credential file cleaned"
  } else {
    foreach ($e in $cleanupErrors) { Log-Line ("CLEANUP FAILED: " + $e) }
  }
}
if ($script:MainOk -and $script:CleanupOk) {
  Log-Line "DOCKER_POSTGRESQL_ACCEPTANCE_PASS"
  Log-Line ("log=" + $Log)
  exit 0
}
Log-Line "DOCKER_POSTGRESQL_ACCEPTANCE_FAIL"
Log-Line ("log=" + $Log)
exit 1
