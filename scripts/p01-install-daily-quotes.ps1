[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$docker = (Get-Command docker.exe -ErrorAction Stop).Source
$action = New-ScheduledTaskAction -Execute $docker -WorkingDirectory $root -Argument 'compose exec -T api python -m app.api.daily_quotes'
$triggers = foreach ($time in '08:00','16:30','21:00','23:00') {
    New-ScheduledTaskTrigger -Daily -At ([datetime]::ParseExact($time, 'HH:mm', $null))
}
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 10) -ExecutionTimeLimit (New-TimeSpan -Minutes 15) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName 'PrivateFundManager-DailyQuotes' -Action $action -Trigger $triggers -Principal $principal -Settings $settings -Description 'Import local daily NAV and ETF close files. No network provider.' -Force
