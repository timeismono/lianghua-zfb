# Business-DB calendar evidence registration (one-off container only).
# Long-running api is never recreated/restarted; temp switches live
# only in the one-off container and die with it (--rm).
$ErrorActionPreference = 'Continue'
$dir = 'C:\Users\Public\pfm-calreg-20261225'
function Assert-Exit($name) {
  if ($LASTEXITCODE -ne 0) { throw "$name failed exit=$LASTEXITCODE" }
  Write-Output "$name exit=0"
}
function Api-Switches {
  $envLines = docker exec lianghua-s023-api-1 printenv
  $sw = @($envLines | Where-Object { $_ -match '^[A-Z0-9_]*_ENABLED=' })
  return $sw
}
# Working dir label contains a non-ASCII user path that PS5.1 console
# encoding corrupts in JSON; locate the single business dir by glob
# and identity-check it instead (never checkout/reset there).
$candidates = @(Get-ChildItem 'C:\Users\*\lianghua-s023-review' -Directory -ErrorAction SilentlyContinue |
  Where-Object { (Test-Path (Join-Path $_.FullName 'docker-compose.yml')) -and (Test-Path (Join-Path $_.FullName 'compose.s023.local.yml')) })
if ($candidates.Count -ne 1) { throw "business dir candidates=$($candidates.Count), expected exactly 1" }
$workDir = $candidates[0].FullName
Write-Output "business_working_dir_found=1 (path not printed: non-ASCII)"
# ASCII substrings survive console encoding; full JSON parse does not.
$labelsRaw = docker inspect lianghua-s023-api-1 --format '{{json .Config.Labels}}'
if ($labelsRaw -notmatch 'pfm-deploy-20261225') { throw 'api config_files label lacks deploy override' }
if ($labelsRaw -notmatch 'lianghua-s023') { throw 'api project label mismatch' }
Write-Output 'api_config_files_label_has_deploy_override=true'
$startedBefore = docker inspect lianghua-s023-api-1 --format '{{.State.StartedAt}}'
Write-Output "api_started_before=$startedBefore"
$swBefore = Api-Switches
Write-Output ("api_switches_before=" + $swBefore.Count + " false=" + @($swBefore | Where-Object { $_ -match '=false$' }).Count)
if ($swBefore.Count -ne 22 -or @($swBefore | Where-Object { $_ -match '=false$' }).Count -ne 22) { throw 'api switches not 22xfalse before' }
Set-Location $workDir
$files = @('-p','lianghua-s023','-f','docker-compose.yml','-f','compose.s023.local.yml','-f','C:\Users\Public\pfm-deploy-20261225\compose.deploy.yml','-f',"$dir\compose.calreg.yml")
Write-Output '=== compose config check (filtered, no secrets printed) ==='
# Byte-preserving redirect: PS pipeline re-encoding corrupts the
# non-ASCII paths inside compose config JSON.
cmd /c "docker compose -p lianghua-s023 -f docker-compose.yml -f compose.s023.local.yml -f C:\Users\Public\pfm-deploy-20261225\compose.deploy.yml -f $dir\compose.calreg.yml config --format json > $dir\compose-config.json 2> $dir\compose-config.err"
Assert-Exit 'compose-config'
$cfg = Get-Content "$dir\compose-config.json" -Raw -Encoding UTF8 | ConvertFrom-Json
Write-Output ("oneoff_image=" + $cfg.services.api.image)
if ($cfg.services.api.image -ne 'lianghua-calreg-api:bb3421e') { throw 'one-off image mismatch' }
$envMap = $cfg.services.api.environment
$on = @(); $off = 0
foreach ($p in $envMap.PSObject.Properties) {
  if ($p.Name -match '_ENABLED$') {
    if ([string]$p.Value -eq 'true') { $on += $p.Name } else { $off++ }
  }
}
Write-Output ("oneoff_switches_on=" + ($on -join ',') + " off=" + $off)
if (($on -join ',') -ne 'QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED,QUANT2_ENABLED' -and ($on -join ',') -ne 'QUANT2_ENABLED,QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED') { throw 'one-off switch set mismatch' }
Write-Output ("oneoff_reviewer_usernames_empty=" + [string]::IsNullOrEmpty([string]$envMap.CALENDAR_REVIEWER_USERNAMES))
$reg = @('python','/calreg/calendar_evidence_register.py','register','--repo-root','/calreg','--evidence-dir','/calreg','--expect-db','private_fund_manager','--expect-user','pfm','--expect-alembic','0032_quant2_c09_cov')
Write-Output '=== business dry-run (no write) ==='
docker compose @files run --rm --no-deps -T api @reg --out /calreg/business-dryrun.json
Assert-Exit 'business-dryrun'
Write-Output '=== business execute (PENDING only) ==='
docker compose @files run --rm --no-deps -T api @reg --execute --out /calreg/business-execute.json
Assert-Exit 'business-execute'
Write-Output '=== business status ==='
docker compose @files run --rm --no-deps -T api python /calreg/calendar_evidence_register.py status --out /calreg/business-status.json
Assert-Exit 'business-status'
Write-Output '=== post checks: running api untouched ==='
$startedAfter = docker inspect lianghua-s023-api-1 --format '{{.State.StartedAt}}'
Write-Output "api_started_after=$startedAfter"
if ($startedAfter -ne $startedBefore) { throw 'api container was restarted' }
$swAfter = Api-Switches
Write-Output ("api_switches_after=" + $swAfter.Count + " false=" + @($swAfter | Where-Object { $_ -match '=false$' }).Count)
if ($swAfter.Count -ne 22 -or @($swAfter | Where-Object { $_ -match '=false$' }).Count -ne 22) { throw 'api switches not 22xfalse after' }
$rev = docker exec lianghua-s023-api-1 printenv CALENDAR_REVIEWER_USERNAMES
Write-Output ("api_reviewer_usernames_empty=" + [string]::IsNullOrEmpty($rev))
try { Write-Output ("health=" + (Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:18000/health' -TimeoutSec 10).Content) } catch { throw 'health failed' }
try { $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:18000/api/v1/quant2/data/status' -TimeoutSec 10; Write-Output ("quant2_status_http=" + $r.StatusCode) } catch { Write-Output ("quant2_status_http=" + [int]$_.Exception.Response.StatusCode) }
Write-Output '=== db recount ==='
$sql = @"
SELECT 'alembic=' || version_num FROM alembic_version;
SELECT 'ann|' || id || '|' || market || '|' || encode(convert_to(announcement_id,'UTF8'),'hex') || '|' || verification_status || '|' || evidence_type || '|' || submitted_by || '|' || coalesce(source_document_sha256,'NULL') || '|' || structured_payload_sha256 || '|' || observed_at || '|' || coalesce(published_at::text,'NULL') || '|' || coalesce(verified_by,'NULL') FROM quant2_calendar_announcements ORDER BY created_at;
SELECT 'reviews=' || count(*) FROM quant2_calendar_announcement_reviews;
SELECT 'snapshots=' || count(*) FROM quant2_calendar_snapshots;
SELECT 'trading_calendar=' || count(*) FROM quant2_trading_calendar;
SELECT 'funds=' || count(*) FROM quant2_funds;
SELECT 'nav=' || count(*) FROM quant2_fund_nav;
SELECT 'nav_versions=' || count(*) FROM quant2_fund_nav_versions;
SELECT 'holdings_q2=' || count(*) FROM quant2_fund_holdings;
SELECT 'news=' || count(*) FROM quant2_news_items;
SELECT 'links=' || count(*) FROM quant2_news_entity_links;
SELECT 'impacts=' || count(*) FROM quant2_news_fund_impacts;
SELECT 'sync_running=' || count(*) FROM quant2_sync_runs WHERE status='running';
SELECT 'nav_batch|' || status || '|' || coalesce(params->>'day','') || '|' || coalesce(params->>'day_count','') || '|' || coalesce(params->>'paused','') FROM quant2_sync_runs WHERE job_type='nav_batch' ORDER BY started_at DESC LIMIT 3;
"@
$sql | docker exec -i lianghua-s023-db-1 sh -c 'psql -v ON_ERROR_STOP=1 -At -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
Assert-Exit 'db-recount'
Write-Output 'BUSINESS_DONE'
