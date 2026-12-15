[CmdletBinding()]
param(
    [ValidatePattern('^(?:[01]\d|2[0-3]):[0-5]\d$')]
    [string]$DailyBackupTime = "02:00",
    [ValidatePattern('^(?:[01]\d|2[0-3]):[0-5]\d$')]
    [string]$WeeklyRestoreTime = "03:00"
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$backupScript = Join-Path $repoRoot "scripts/p01-backup.ps1"
$restoreScript = Join-Path $repoRoot "scripts/p01-restore-verify.ps1"
Push-Location $repoRoot

try {
if (-not (Test-Path ".env")) { throw "Run this from the repository after completing local setup." }
if (-not (Test-Path ".secrets/restic-password")) { throw "Initialize the encrypted backup repository first." }
if (-not (Test-Path "backups/restic/snapshots")) { throw "Create the first encrypted backup before installing the weekly restore task." }
if (-not (Get-Command Register-ScheduledTask -ErrorAction SilentlyContinue)) { throw "Windows Task Scheduler cmdlets are unavailable." }

$powerShell = Join-Path $PSHOME "powershell.exe"
if (-not (Test-Path $powerShell)) { $powerShell = (Get-Command powershell.exe -ErrorAction Stop).Source }
$principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Hours 2) -MultipleInstances IgnoreNew

$backupAction = New-ScheduledTaskAction -Execute $powerShell -Argument ('-NoProfile -ExecutionPolicy Bypass -File "{0}"' -f $backupScript) -WorkingDirectory $repoRoot
$backupTrigger = New-ScheduledTaskTrigger -Daily -At ([datetime]::ParseExact($DailyBackupTime, "HH:mm", $null))
Register-ScheduledTask -TaskName "PrivateFundManager-DailyEncryptedBackup" -Action $backupAction -Trigger $backupTrigger -Principal $principal -Settings $settings -Description "Daily encrypted PostgreSQL backup for the local Private Fund Manager." -Force | Out-Null

$restoreAction = New-ScheduledTaskAction -Execute $powerShell -Argument ('-NoProfile -ExecutionPolicy Bypass -File "{0}"' -f $restoreScript) -WorkingDirectory $repoRoot
$restoreTrigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At ([datetime]::ParseExact($WeeklyRestoreTime, "HH:mm", $null))
Register-ScheduledTask -TaskName "PrivateFundManager-WeeklyRestoreVerification" -Action $restoreAction -Trigger $restoreTrigger -Principal $principal -Settings $settings -Description "Weekly encrypted backup integrity and isolated PostgreSQL restore verification." -Force | Out-Null

Write-Host "Scheduled daily encrypted backup at $DailyBackupTime and weekly restore verification on Sunday at $WeeklyRestoreTime."
Write-Host "Tasks run only in the current interactive user session; Docker Desktop must be running."
Write-Host "Review logs/backup after each run. StartWhenAvailable retries missed runs when the user session is available."
}
finally {
    Pop-Location
}
