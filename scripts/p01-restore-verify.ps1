[CmdletBinding()]
param(
    [ValidatePattern('^(latest|[a-f0-9]{8,64})$')]
    [string]$Snapshot = "latest",
    [switch]$KeepDatabase
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $repoRoot

try {
    if (-not (Test-Path ".env")) { throw "Missing .env. Complete the P01 local setup first." }
    if (-not (Test-Path ".secrets/restic-password")) { throw "Missing backup key. Run scripts/p01-backup-init.ps1 first." }
    if (-not (Test-Path "backups/restic/config")) { throw "Encrypted repository is not initialized." }

    New-Item -ItemType Directory -Force -Path "logs/backup" | Out-Null
    $logPath = Join-Path $repoRoot ("logs/backup/restore-verify-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".log")
    $keep = if ($KeepDatabase) { "true" } else { "false" }
    Write-Host "Verifying snapshot '$Snapshot' in a new isolated PostgreSQL database."
    $arguments = @("compose", "--profile", "backup", "run", "--build", "--no-deps", "--rm", "backup", "restore-verify", $Snapshot, $keep)
    # Windows PowerShell 5.1 treats redirected Docker progress as errors.
    try {
        $ErrorActionPreference = "Continue"
        $output = & docker @arguments 2>&1
        $dockerExit = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = "Stop"
    }
    $output | ForEach-Object { $_.ToString() } | Out-File -FilePath $logPath -Append -Encoding utf8
    $output | ForEach-Object { Write-Host $_ }
    if ($dockerExit -ne 0) { throw "Restore verification failed. Review logs/backup and keep the active database untouched." }
    Write-Host "P01 isolated restore verification: PASS" -ForegroundColor Green
}
catch {
    Write-Host "P01 isolated restore verification: FAILED" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
finally {
    Pop-Location
}
