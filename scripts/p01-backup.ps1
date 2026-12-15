[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $repoRoot

try {
    if (-not (Test-Path ".env")) { throw "Missing .env. Complete the P01 local setup first." }
    if (-not (Test-Path ".secrets/restic-password")) { throw "Missing backup key. Run scripts/p01-backup-init.ps1 first." }
    if (-not (Test-Path "backups/restic/config")) { throw "Encrypted repository is not initialized. Run scripts/p01-backup-init.ps1 first." }
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw "Docker CLI not found." }

    New-Item -ItemType Directory -Force -Path "logs/backup" | Out-Null
    $logPath = Join-Path $repoRoot ("logs/backup/daily-" + (Get-Date -Format "yyyyMMdd") + ".log")
    Write-Host "Starting encrypted PostgreSQL backup. Log: logs/backup/$([System.IO.Path]::GetFileName($logPath))"
    # Windows PowerShell 5.1 treats redirected Docker progress as errors.
    try {
        $ErrorActionPreference = "Continue"
        $output = & docker compose --profile backup run --build --no-deps --rm backup backup 2>&1
        $dockerExit = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = "Stop"
    }
    $output | ForEach-Object { $_.ToString() } | Out-File -FilePath $logPath -Append -Encoding utf8
    $output | ForEach-Object { Write-Host $_ }
    if ($dockerExit -ne 0) { throw "Encrypted backup failed. Review the local backup log; do not delete existing snapshots." }
    Write-Host "P01 encrypted backup: PASS" -ForegroundColor Green
}
catch {
    Write-Host "P01 encrypted backup: FAILED" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
finally {
    Pop-Location
}
