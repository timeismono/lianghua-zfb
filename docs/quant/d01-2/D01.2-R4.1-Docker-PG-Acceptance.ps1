# D01.2-R4.1 Docker PostgreSQL acceptance (owner PC, PowerShell 5.1)
# DOCKER_POSTGRES=BLOCKED until this script is run on the owner PC and
# the log is returned. Embedded pgserver results do NOT substitute.
# Safety: production DB is only backed up + read; all migration /
# concurrency tests run in an isolated test database; no downgrade on
# production; password is never printed or written to the log.
param(
  [string]$ProjectDir = "D:\ChatGPT\2026-12-15\files-mentioned-by-the-user-codex\lianghua-s023",
  [string]$ApiBase = "http://localhost:18000"
)
$ErrorActionPreference = "Stop"
Set-Location $ProjectDir
$Log = Join-Path $ProjectDir ("d012-r41-docker-acceptance-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".log")
function Step($Name, [scriptblock]$Body) {
  "=== $Name ===" | Tee-Object -FilePath $Log -Append
  & $Body 2>&1 | Tee-Object -FilePath $Log -Append
  if ($LASTEXITCODE -ne 0) { throw "STEP FAILED: $Name exit=$LASTEXITCODE" }
  "exit=0" | Tee-Object -FilePath $Log -Append
}
# 0. Code overlay must already be applied (R4.1 uncommitted). WARNING:
# do NOT plain `docker compose up` before backup: api startup runs
# alembic upgrade head against the existing database.
Step "1 compose ps" { docker compose ps }
Step "2 postgres version" { docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "select version()"' }
Step "3 backup production (read-only)" {
  $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
  docker compose exec -T db sh -c "pg_dump -U `"`$POSTGRES_USER`" -d `"`$POSTGRES_DB`" -Fc -f /tmp/backup-$stamp.dump"
  docker compose cp "db:/tmp/backup-$stamp.dump" ".\backup-$stamp.dump"
  Get-FileHash ".\backup-$stamp.dump" -Algorithm SHA256
}
Step "4 alembic current (production, read-only)" { docker compose exec -T api python -m alembic current }
Step "5 create isolated test db + upgrade 0012->head + check" {
  docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d postgres -tAc "DROP DATABASE IF EXISTS r41_acceptance"'
  docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d postgres -tAc "CREATE DATABASE r41_acceptance"'
  docker compose exec -T -e DATABASE_URL_OVERRIDE=1 api sh -c 'export DATABASE_URL="postgresql+psycopg://$POSTGRES_USER:$POSTGRES_PASSWORD@db:5432/r41_acceptance"; python -m alembic upgrade 0012_quant2_d01_calendar && python -m alembic upgrade head && python -m alembic current && python -m alembic heads && python -m alembic check'
}
Step "6 A-B-A + PG concurrency tests against isolated db" {
  docker compose exec -T api sh -c 'export R41_TEST_PG_URL="postgresql+psycopg://$POSTGRES_USER:$POSTGRES_PASSWORD@db:5432/r41_acceptance"; python -m pytest tests/test_quant2_d012_r4.py -q -k r41'
}
Step "7 downgrade/upgrade isolated db only" {
  docker compose exec -T api sh -c 'export DATABASE_URL="postgresql+psycopg://$POSTGRES_USER:$POSTGRES_PASSWORD@db:5432/r41_acceptance"; python -m alembic downgrade 0013_quant2_d012_r4 && python -m alembic upgrade head && python -m alembic check'
}
Step "8 business data integrity (production counts, read-only)" {
  docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "select (select count(*) from users),(select count(*) from quant2_calendar_snapshots),(select count(*) from quant2_trading_calendar)"'
}
Step "9 api health/ready" {
  Invoke-RestMethod "$ApiBase/health"
  Invoke-RestMethod "$ApiBase/ready"
}
Step "10 idle in transaction check" {
  docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "select count(*) from pg_stat_activity where state = ''idle in transaction''"'
}
"DOCKER_POSTGRES_ACCEPTANCE_DONE log=$Log" | Tee-Object -FilePath $Log -Append
