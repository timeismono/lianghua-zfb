# PS5.1: docker writes progress to stderr; with 'Stop' that becomes a
# terminating NativeCommandError. Rely on explicit exit-code asserts.
$ErrorActionPreference = 'Continue'
$dir = 'C:\Users\Public\pfm-calreg-20261225'
Set-Location $dir
function Assert-Exit($name) {
  if ($LASTEXITCODE -ne 0) { throw "$name failed exit=$LASTEXITCODE" }
  Write-Output "$name exit=0"
}
Write-Output '=== build one-off image from c10 clone backend ==='
docker build -t lianghua-calreg-api:bb3421e 'C:\Users\Public\lianghua-c10-20261225\backend' | Select-Object -Last 3
Assert-Exit 'docker-build'
$env:CALREG_PW = [guid]::NewGuid().ToString('N')
try {
  Write-Output '=== rehearsal db up (isolated project/volume) ==='
  docker compose -p lianghua-calreg-rehearsal -f "$dir\compose.rehearsal.yml" up -d db
  Assert-Exit 'rehearsal-db-up'
  $healthy = $false
  for ($i = 0; $i -lt 30; $i++) {
    $h = docker inspect lianghua-calreg-rehearsal-db-1 --format '{{.State.Health.Status}}'
    if ($h -eq 'healthy') { $healthy = $true; break }
    Start-Sleep -Seconds 2
  }
  if (-not $healthy) { throw 'rehearsal db not healthy' }
  Write-Output 'rehearsal db healthy'
  Write-Output '=== alembic upgrade head (rehearsal only) ==='
  docker compose -p lianghua-calreg-rehearsal -f "$dir\compose.rehearsal.yml" run --rm --no-deps -T api alembic upgrade head | Select-Object -Last 5
  Assert-Exit 'rehearsal-alembic'
  $reg = @('python','/calreg/calendar_evidence_register.py','register','--repo-root','/calreg','--evidence-dir','/calreg','--expect-db','calreg_rehearsal','--expect-user','calreg','--expect-alembic','0032_quant2_c09_cov')
  Write-Output '=== rehearsal dry-run ==='
  docker compose -p lianghua-calreg-rehearsal -f "$dir\compose.rehearsal.yml" run --rm --no-deps -T api @reg --out /calreg/rehearsal-dryrun.json
  Assert-Exit 'rehearsal-dryrun'
  Write-Output '=== rehearsal execute ==='
  docker compose -p lianghua-calreg-rehearsal -f "$dir\compose.rehearsal.yml" run --rm --no-deps -T api @reg --execute --out /calreg/rehearsal-execute.json
  Assert-Exit 'rehearsal-execute'
  Write-Output '=== rehearsal execute again (idempotent) ==='
  docker compose -p lianghua-calreg-rehearsal -f "$dir\compose.rehearsal.yml" run --rm --no-deps -T api @reg --execute --out /calreg/rehearsal-execute2.json
  Assert-Exit 'rehearsal-execute2'
  Write-Output '=== rehearsal review guard ==='
  docker compose -p lianghua-calreg-rehearsal -f "$dir\compose.rehearsal.yml" run --rm --no-deps -T api python /calreg/review_guard_check.py | Tee-Object -FilePath "$dir\rehearsal-review-guard.txt"
  Assert-Exit 'rehearsal-review-guard'
  Write-Output '=== rehearsal status ==='
  docker compose -p lianghua-calreg-rehearsal -f "$dir\compose.rehearsal.yml" run --rm --no-deps -T api python /calreg/calendar_evidence_register.py status --out /calreg/rehearsal-status.json
  Assert-Exit 'rehearsal-status'
} finally {
  Write-Output '=== rehearsal teardown (own project only) ==='
  docker compose -p lianghua-calreg-rehearsal -f "$dir\compose.rehearsal.yml" down -v
  Write-Output "teardown exit=$LASTEXITCODE"
  $left = @(docker ps -a --filter 'label=com.docker.compose.project=lianghua-calreg-rehearsal' --format '{{.Names}}')
  Write-Output ("rehearsal_containers_left=" + $left.Count)
  $vols = @(docker volume ls --filter 'name=lianghua-calreg-rehearsal' --format '{{.Name}}')
  Write-Output ("rehearsal_volumes_left=" + $vols.Count)
  Remove-Item Env:CALREG_PW -ErrorAction SilentlyContinue
}
Write-Output 'REHEARSAL_DONE'
