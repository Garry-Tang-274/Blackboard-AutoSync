"""Windows PowerShell integration, with every scheduler command replaced by a stub."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(os.name == 'nt', 'Windows Task Scheduler wrapper')
class SchedulerTests(unittest.TestCase):
    def test_only_tasks_pointing_to_the_current_copy_are_changed(self):
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(prefix='sync (test) ') as directory:
            root = Path(directory)
            for script in ['schedule-common.ps1', 'schedule.ps1', 'install-daily-catchup.ps1']:
                shutil.copyfile(project / script, root / script)
            harness = root / 'simulate.ps1'
            harness.write_text(SIMULATION, encoding='ascii')
            result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-File', str(harness)],
                                    cwd=root, capture_output=True, text=True, errors='replace', timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('simulation passed', result.stdout)


SIMULATION = r"""
$ErrorActionPreference = 'Stop'
Import-Module Microsoft.PowerShell.Management, Microsoft.PowerShell.Utility
$PSModuleAutoLoadingPreference = 'None'
if (Get-Module ScheduledTasks) { throw 'The scheduler must not be loaded.' }
$tasks = @{}
$changes = New-Object 'System.Collections.Generic.List[string]'
function Get-ScheduledTask($TaskName, $TaskPath) {
    if ($TaskPath -ne '\') { throw 'Unexpected task path' }
    return $tasks[$TaskName]
}
function Get-ScheduledTaskInfo { return @{} }
function New-ScheduledTaskTrigger([switch]$AtLogOn, [switch]$Daily, [switch]$Once, $At, $User, $RepetitionInterval) {
    if ($Daily) { return @{CimClass=@{CimClassName='MSFT_TaskDailyTrigger'}} }
    if ($AtLogOn) {
        return @{Enabled=$true; CimClass=@{CimClassName='MSFT_TaskLogonTrigger'}}
    }
    return @{Enabled=$true; CimClass=@{CimClassName='MSFT_TaskTimeTrigger'}
             Repetition=@{Interval=[System.Xml.XmlConvert]::ToString([TimeSpan]$RepetitionInterval)}}
}
function New-ScheduledTaskSettingsSet { return @{} }
function New-ScheduledTaskPrincipal { return @{} }
function New-ScheduledTaskAction($WorkingDirectory, $Argument) {
    return @{WorkingDirectory=$WorkingDirectory; Arguments=$Argument}
}
function Register-ScheduledTask($TaskName, $Action, $Trigger, [switch]$Force) {
    if ($tasks[$TaskName] -and -not $Force) { throw 'Unexpected overwrite' }
    $tasks[$TaskName] = @{TaskName=$TaskName; Actions=@($Action); Triggers=$Trigger; State='Ready'}
    $changes.Add("register $TaskName")
}
function Set-ScheduledTask($TaskName, $Trigger) { $tasks[$TaskName].Triggers=$Trigger; $changes.Add("set $TaskName") }
function Enable-ScheduledTask($TaskName) { $tasks[$TaskName].State='Ready'; $changes.Add("enable $TaskName") }
function Disable-ScheduledTask($TaskName) { $tasks[$TaskName].State='Disabled'; $changes.Add("disable $TaskName") }
function Unregister-ScheduledTask($TaskName) { $changes.Add("remove $TaskName"); $tasks.Remove($TaskName) }
function Expect($Expected) {
    if (($changes -join ';') -ne $Expected) { throw "Expected [$Expected], got [$changes]" }
    $changes.Clear()
}
function Add-Fixture($Name, $Root, $Script) {
    $argsText = '-NoProfile -WindowStyle Hidden -File "' + (Join-Path $Root $Script) + '"'
    $tasks[$Name] = @{TaskName=$Name; Actions=@(@{WorkingDirectory=$Root; Arguments=$argsText})}
}

. .\schedule-common.ps1
$interval = $taskName
$dailyName = $dailyTaskName
$legacy = 'Blackboard-Daily-2000-CatchUp'
$morning = 'Blackboard-Daily-0800-CatchUp'
$other = Join-Path $PSScriptRoot 'other'
Add-Fixture $legacy $other 'daily-catchup.ps1'
Add-Fixture $morning $other 'daily-catchup.ps1'
'{"schedule_enabled":true}' | Set-Content config.json
New-Item -ItemType Directory -Path reports | Out-Null
'{"status":"partial","courses":[{}],"counts":{"pages":0}}' | Set-Content reports\latest.json
& .\schedule.ps1 -Action apply
& .\schedule.ps1 -Action disable
& .\schedule.ps1 -Action remove
Expect ''
'{"status":"partial","courses":[{}],"counts":{"pages":1}}' | Set-Content reports\latest.json
& .\schedule.ps1 -Action apply
Expect "register $interval"
& .\schedule.ps1 -Action apply
Expect ''
& .\schedule.ps1 -Action disable
& .\schedule.ps1 -Action apply
Expect "disable $interval;enable $interval"
'{"schedule_enabled":true,"schedule_every_hours":1}' | Set-Content config.json
& .\schedule.ps1 -Action apply
& .\schedule.ps1 -Action apply
Expect "set $interval"
if ($tasks[$interval].Triggers[0].Repetition.Interval -ne 'PT1H') { throw 'Wrong interval' }
$tasks[$interval].Triggers[0].EndBoundary='2001-01-01T00:00:00'
& .\schedule.ps1 -Action apply
Expect "set $interval"
$tasks[$interval].Triggers[1].Enabled=$false
& .\schedule.ps1 -Action apply
Expect "set $interval"
& .\install-daily-catchup.ps1
Expect "register $dailyName;disable $interval"
$statePath = '.state\study-handoff\daily-sync.json'
if (-not (Get-Content $statePath -Raw | ConvertFrom-Json).installed_date) { throw 'No install date' }
'{"handled_date":"2026-10-27"}' | Set-Content $statePath
& .\install-daily-catchup.ps1 -VerifyOnly
& .\schedule.ps1 -Action install
Expect ''
& .\schedule.ps1 -Action apply
Expect "disable $interval;enable $dailyName"
& .\schedule.ps1 -Action remove
Expect "remove $dailyName"
Add-Fixture $legacy $PSScriptRoot 'daily-catchup.ps1'
Add-Fixture $morning $PSScriptRoot 'daily-catchup.ps1'
& .\install-daily-catchup.ps1
Expect "register $legacy;disable $interval;disable $morning"
if ((Get-Content $statePath -Raw | ConvertFrom-Json).handled_date -ne '2026-10-27') { throw 'State reset' }
& .\schedule.ps1 -Action disable
Expect "disable $interval;disable $legacy"
Add-Fixture $dailyName $other 'daily-catchup.ps1'
$tasks[$dailyName].Actions[0].WorkingDirectory = $PSScriptRoot
try { & .\install-daily-catchup.ps1; throw 'Collision accepted' }
catch { if ($_.Exception.Message -notlike '*does not point to this installation*') { throw } }
Expect ''
Write-Output 'simulation passed'
"""
