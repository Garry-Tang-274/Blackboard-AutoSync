[CmdletBinding()]
param([switch]$VerifyOnly)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'schedule-common.ps1')
$name = $dailyTaskName
if (-not $VerifyOnly) {
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $action = New-ScheduledTaskAction -Execute (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe') -Argument ('-NoProfile -WindowStyle Hidden -File "' + (Join-Path $taskRoot 'daily-catchup.ps1') + '"') -WorkingDirectory $taskRoot
    $firstRun = (Get-Date).Date.AddHours(20)
    if ($firstRun -le (Get-Date)) { $firstRun = $firstRun.AddDays(1) }
    $daily = New-ScheduledTaskTrigger -Daily -At $firstRun
    $logon = New-ScheduledTaskTrigger -AtLogOn -User $user
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 4) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskPath '\' -TaskName $name -Action $action -Trigger @($daily,$logon) -Principal $principal -Settings $settings -Description 'Daily 20:00 Blackboard sync; catch up at Windows logon if missed; deduplicate by local day.' -Force:([bool]$dailyTask) | Out-Null
    # A first logon after a missed evening needs the installation date to catch up.
    $statePath = Join-Path $taskRoot '.state\study-handoff\daily-sync.json'
    if (-not (Test-Path -LiteralPath $statePath)) {
        $day = [TimeZoneInfo]::ConvertTimeBySystemTimeZoneId([DateTime]::UtcNow, 'China Standard Time')
        $seed = @{installed_date = $day.ToString('yyyy-MM-dd', [cultureinfo]::InvariantCulture)} | ConvertTo-Json
        [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($statePath)) | Out-Null
        $seed | Out-File -LiteralPath $statePath -Encoding ascii -NoClobber
    }
    if ($existing) { Disable-ScheduledTask -TaskPath '\' -TaskName $taskName | Out-Null }
    $legacy = Get-ProjectTask 'Blackboard-Daily-0800-CatchUp' 'daily-catchup.ps1' -Legacy
    if ($legacy) { Disable-ScheduledTask -TaskPath '\' -TaskName $legacy.TaskName | Out-Null }
}
Get-ScheduledTask -TaskPath '\' -TaskName $name | Select-Object TaskName,State,@{Name='StartWhenAvailable';Expression={$_.Settings.StartWhenAvailable}},@{Name='Triggers';Expression={$_.Triggers.CimClass.CimClassName -join ','}}
Get-ScheduledTaskInfo -TaskPath '\' -TaskName $name | Select-Object LastRunTime,LastTaskResult,NextRunTime
