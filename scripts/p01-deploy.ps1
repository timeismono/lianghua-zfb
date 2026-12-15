param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
function Invoke-Compose {
    & docker compose @args
    if ($LASTEXITCODE -ne 0) { throw "Compose failed: $args" }
}
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    Write-Host '1/4 Checking existing local installation...'
    foreach ($file in '.env','.secrets/restic-password','backups/restic/config') {
        if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing $file" }
    }
    Invoke-Compose config -q
    $id = Invoke-Compose ps -aq db
    if (!$id) { throw 'Existing database container missing. No database will be created.' }
    $mounts = docker inspect --format '{{json .Mounts}}' $id | ConvertFrom-Json
    $volume = ($mounts | Where-Object Destination -eq '/var/lib/postgresql/data').Name
    if ($LASTEXITCODE -or $volume -ne 'private-fund-manager_postgres_data') { throw 'Unexpected database volume' }
    Invoke-Compose start --wait --wait-timeout 100 db
    Write-Host '2/4 Creating encrypted pre-deployment snapshot...'
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$PSScriptRoot/p01-backup.ps1"
    if ($LASTEXITCODE) { throw 'Pre-deployment backup failed' }
    Write-Host '3/4 Deploying API and frontend...'
    Invoke-Compose up --build --no-deps -d api frontend
    Write-Host '4/4 Checking API and frontend proxy...'
    $url = 'http://127.0.0.1:5173'
    $deadline = (Get-Date).AddMinutes(3)
    do {
        try {
            $api = Invoke-RestMethod 'http://127.0.0.1:8000/ready' -TimeoutSec 4
            $proxy = Invoke-RestMethod "$url/ready" -TimeoutSec 4
            $page = Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 4
            if ($api.status -eq 'ready' -and $proxy.status -eq 'ready' -and $page.Content.Contains('/src/main.ts')) {
                Write-Host "P01 ready: $url" -ForegroundColor Green
                if (!$NoBrowser) { Start-Process $url }
                return
            }
        } catch { Write-Verbose $_ }
        Start-Sleep 2
    } while ((Get-Date) -lt $deadline)
    throw 'Readiness timeout. Check docker compose logs api frontend.'
} finally { Pop-Location }
