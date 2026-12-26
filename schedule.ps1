[CmdletBinding()]
param(
    [ValidateSet('install','apply','status','disable','enable','remove')][string]$Action = 'status',
    [ValidateRange(1,24)][int]$EveryHours = 6
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'schedule-common.ps1')
if ($dailyTask) {
    if ($Action -eq 'install') { Write-Host 'Daily schedule already installed.'; exit 0 }
    if ($existing -and $Action -in 'apply','enable','disable') {
        Disable-ScheduledTask -TaskPath '\' -TaskName $taskName | Out-Null
    }
    $existing = $dailyTask
    $taskName = $dailyTaskName
}
if ($Action -eq 'apply') {
    $config = Get-Content -LiteralPath (Join-Path $taskRoot 'config.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $scheduleEnabled = $true
    if ($null -ne $config.schedule_enabled) { $scheduleEnabled = [bool]$config.schedule_enabled }
    if (-not $scheduleEnabled) {
        if ($existing) { Disable-ScheduledTask -TaskPath '\' -TaskName $taskName | Out-Null }
        Write-Host 'Automatic synchronization disabled.'
        exit 0
    }
    if ($dailyTask) {
        Enable-ScheduledTask -TaskPath '\' -TaskName $taskName | Out-Null
        Write-Host 'Daily 20:00 and logon catch-up schedule enabled.'
        exit 0
    }
    if ($null -ne $config.schedule_every_hours) { $EveryHours = [int]$config.schedule_every_hours }
    if ($EveryHours -lt 1 -or $EveryHours -gt 24) { throw 'Schedule interval must be 1-24 hours.' }
    if ($existing) {
        # SYNC.cmd also applies the current preferences. Do not reset a matching
        # trigger to five minutes from now after every manual download.
        $periodic = @($existing.Triggers | Where-Object { $_.Repetition.Interval })
        $logon = @($existing.Triggers | Where-Object { $_.CimClass.CimClassName -eq 'MSFT_TaskLogonTrigger' })
        $interval = New-TimeSpan -Hours $EveryHours
        $unchanged = ($existing.Triggers.Count -eq 2 -and $periodic.Count -eq 1 -and $logon.Count -eq 1 -and
            $periodic[0].CimClass.CimClassName -eq 'MSFT_TaskTimeTrigger' -and
            $periodic[0].Enabled -and $logon[0].Enabled -and
            -not $periodic[0].Repetition.Duration -and -not $periodic[0].EndBoundary -and
            [System.Xml.XmlConvert]::ToTimeSpan($periodic[0].Repetition.Interval) -eq $interval)
        if (-not $unchanged) {
            $timer = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval $interval
            $onLogin = New-ScheduledTaskTrigger -AtLogOn -User ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name)
            Set-ScheduledTask -TaskPath '\' -TaskName $taskName -Trigger @($timer,$onLogin) | Out-Null
        }
        if ($existing.State -eq 'Disabled') { Enable-ScheduledTask -TaskPath '\' -TaskName $taskName | Out-Null }
        Write-Host ('Schedule active: every ' + $EveryHours + ' hours.')
        exit 0
    }
}
switch ($Action) {
    { $_ -in 'install','apply' } {
        $reportPath = Join-Path $taskRoot 'reports\latest.json'
        $report = if (Test-Path -LiteralPath $reportPath) {
            Get-Content -Raw -LiteralPath $reportPath -Encoding UTF8 | ConvertFrom-Json
        }
        if ($report.status -notin 'synced','partial' -or $report.courses.Count -lt 1 -or $report.counts.pages -lt 1) {
            if ($Action -eq 'apply') { Write-Host 'Schedule saved; read at least one course page before installation.'; exit 0 }
            throw 'A connected course synchronization is required before scheduling.'
        }
        if ($existing) { Write-Host ('Scheduled task already exists: ' + $taskName); break }
        $hostPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
        $runnerPath = Join-Path $taskRoot 'scheduled-run.ps1'
        $taskAction = New-ScheduledTaskAction -Execute $hostPath -Argument ('-NoProfile -WindowStyle Hidden -File "' + $runnerPath + '"') -WorkingDirectory $taskRoot
        $periodic = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Hours $EveryHours)
        $onLogin = New-ScheduledTaskTrigger -AtLogOn -User ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name)
        $principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
        $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 4) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
        Register-ScheduledTask -TaskPath '\' -TaskName $taskName -Action $taskAction -Trigger @($periodic,$onLogin) -Principal $principal -Settings $settings -Description 'Read-only Blackboard course material synchronization; every 6 hours by default.' | Out-Null
        Write-Host ('Scheduled task installed: ' + $taskName + ' / every ' + $EveryHours + ' hours and at user logon.')
    }
    'status' {
        if ($existing) { $existing | Select-Object TaskName,State; Get-ScheduledTaskInfo -TaskPath '\' -TaskName $taskName | Select-Object LastRunTime,LastTaskResult,NextRunTime }
        else { Write-Host 'Not scheduled yet; complete the first course synchronization in START.cmd.' }
    }
    'disable' { if ($existing) { Disable-ScheduledTask -TaskPath '\' -TaskName $taskName | Out-Null } }
    'enable' { if ($existing) { Enable-ScheduledTask -TaskPath '\' -TaskName $taskName | Out-Null } }
    'remove' { if ($existing) { Unregister-ScheduledTask -TaskPath '\' -TaskName $taskName -Confirm:$false } }
}
