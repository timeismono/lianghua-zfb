# SSE admission review runner (one-off container only).
# Usage: run-review.ps1 -Mode dry-run|review|status -Image <tag>
# Long-running api is never restarted; temp switches die with --rm.
param(
  [Parameter(Mandatory=$true)][ValidateSet('dry-run','review','status')][string]$Mode,
  [Parameter(Mandatory=$true)][string]$Image,
  [string]$OutName = ''
)
if (-not $OutName) { $OutName = "sse-$Mode.json" }
$ErrorActionPreference = 'Continue'
$dir = 'C:\Users\Public\pfm-sse-review-20261226'
$env:SSE_API_IMAGE = $Image
if ($Mode -eq 'review') { $env:SSE_REVIEWERS = '3266492408' } else { $env:SSE_REVIEWERS = '' }
function Assert-Exit($name) {
  if ($LASTEXITCODE -ne 0) { throw "$name failed exit=$LASTEXITCODE" }
  Write-Output "$name exit=0"
}
function Api-Switches {
  $envLines = docker exec lianghua-s023-api-1 printenv
  return @($envLines | Where-Object { $_ -match '^[A-Z0-9_]*_ENABLED=' })
}
function Check-Api($phase) {
  $sw = Api-Switches
  $falseCount = @($sw | Where-Object { $_ -match '=false$' }).Count
  Write-Output ("api_switches_" + $phase + "=" + $sw.Count + " false=" + $falseCount)
  if ($sw.Count -ne 23 -or $falseCount -ne 23) { throw "api switches not 23xfalse $phase" }
  $rev = docker exec lianghua-s023-api-1 printenv CALENDAR_REVIEWER_USERNAMES
  Write-Output ("api_reviewer_usernames_empty_" + $phase + "=" + [string]::IsNullOrEmpty($rev))
  if (-not [string]::IsNullOrEmpty($rev)) { throw "api reviewer list not empty $phase" }
  try { Write-Output ("health_" + $phase + "=" + (Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:18000/health' -TimeoutSec 10).Content) }
  catch { throw "health failed $phase" }
  try { $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:18000/api/v1/quant2/data/status' -TimeoutSec 10; Write-Output ("quant2_status_http_" + $phase + "=" + $r.StatusCode) }
  catch { Write-Output ("quant2_status_http_" + $phase + "=" + [int]$_.Exception.Response.StatusCode) }
}
$candidates = @(Get-ChildItem 'C:\Users\*\lianghua-s023-review' -Directory -ErrorAction SilentlyContinue |
  Where-Object { (Test-Path (Join-Path $_.FullName 'docker-compose.yml')) -and (Test-Path (Join-Path $_.FullName 'compose.s023.local.yml')) })
if ($candidates.Count -ne 1) { throw "business dir candidates=$($candidates.Count), expected exactly 1" }
$workDir = $candidates[0].FullName
Write-Output "business_working_dir_found=1 (path not printed: non-ASCII)"
$labelsRaw = docker inspect lianghua-s023-api-1 --format '{{json .Config.Labels}}'
if ($labelsRaw -notmatch 'pfm-deploy-20261225') { throw 'api config_files label lacks deploy override' }
if ($labelsRaw -notmatch 'lianghua-s023') { throw 'api project label mismatch' }
Write-Output 'api_config_files_label_has_deploy_override=true'
$startedBefore = docker inspect lianghua-s023-api-1 --format '{{.State.StartedAt}}'
Write-Output "api_started_before=$startedBefore"
Check-Api 'before'
Set-Location $workDir
$files = @('-p','lianghua-s023','-f','docker-compose.yml','-f','compose.s023.local.yml','-f','C:\Users\Public\pfm-deploy-20261225\compose.deploy.yml','-f',"$dir\compose.review.yml")
cmd /c "docker compose -p lianghua-s023 -f docker-compose.yml -f compose.s023.local.yml -f C:\Users\Public\pfm-deploy-20261225\compose.deploy.yml -f $dir\compose.review.yml config --format json > $dir\compose-config-$Mode.json 2> $dir\compose-config-$Mode.err"
Assert-Exit 'compose-config'
$cfg = Get-Content "$dir\compose-config-$Mode.json" -Raw -Encoding UTF8 | ConvertFrom-Json
Write-Output ("oneoff_image=" + $cfg.services.api.image)
if ($cfg.services.api.image -ne $Image) { throw 'one-off image mismatch' }
$envMap = $cfg.services.api.environment
$on = @(); $off = 0
foreach ($p in $envMap.PSObject.Properties) {
  if ($p.Name -match '_ENABLED$') {
    if ([string]$p.Value -eq 'true') { $on += $p.Name } else { $off++ }
  }
}
Write-Output ("oneoff_switches_on=" + (($on | Sort-Object) -join ',') + " off=" + $off)
if ((($on | Sort-Object) -join ',') -ne 'QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED,QUANT2_ENABLED') { throw 'one-off switch set mismatch' }
Write-Output ("oneoff_reviewer_exact_owner=" + ([string]$envMap.CALENDAR_REVIEWER_USERNAMES -eq '3266492408'))
Write-Output "=== sse $Mode (one-off) ==="
docker compose @files run --rm --no-deps -T api python /sse/sse_review_execute.py $Mode --transcription /sse/sse-2026-notice-2025-45.txt --original /sse/SSE-2026-notice-original.html --out "/sse/$OutName"
Assert-Exit "sse-$Mode"
$startedAfter = docker inspect lianghua-s023-api-1 --format '{{.State.StartedAt}}'
Write-Output "api_started_after=$startedAfter"
if ($startedAfter -ne $startedBefore) { throw 'api container was restarted' }
Check-Api 'after'
Write-Output '=== db recount ==='
$sql = @"
SELECT 'alembic=' || version_num FROM alembic_version;
SELECT 'ann|' || market || '|' || verification_status || '|' || evidence_type || '|' || submitted_by || '|' || coalesce(verified_by,'NULL') || '|' || coalesce(source_document_sha256,'NULL') || '|' || source_url FROM quant2_calendar_announcements ORDER BY created_at;
SELECT 'reviews=' || count(*) FROM quant2_calendar_announcement_reviews;
SELECT 'snapshots=' || count(*) FROM quant2_calendar_snapshots;
SELECT 'snap|' || market || '|' || source || '|' || authority_level || '|' || verification_status || '|' || quality_status || '|' || record_count FROM quant2_calendar_snapshots ORDER BY created_at;
SELECT 'trading_calendar=' || count(*) FROM quant2_trading_calendar;
SELECT 'cal|' || market || '|' || is_open || '|' || count(*) FROM quant2_trading_calendar GROUP BY market, is_open ORDER BY market, is_open;
SELECT 'funds=' || count(*) FROM quant2_funds;
SELECT 'nav=' || count(*) FROM quant2_fund_nav;
SELECT 'holdings_q2=' || count(*) FROM quant2_fund_holdings;
SELECT 'news=' || count(*) FROM quant2_news_items;
SELECT 'links=' || count(*) FROM quant2_news_entity_links;
SELECT 'impacts=' || count(*) FROM quant2_news_fund_impacts;
SELECT 'sync_running=' || count(*) FROM quant2_sync_runs WHERE status='running';
"@
$sql | docker exec -i lianghua-s023-db-1 sh -c 'psql -v ON_ERROR_STOP=1 -At -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
Assert-Exit 'db-recount'
Write-Output "SSE_${Mode}_DONE"
