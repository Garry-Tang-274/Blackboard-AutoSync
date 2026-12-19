# Keep the existing interval task name so upgrades can find the installed task.
$taskRoot = $PSScriptRoot
$sha = [System.Security.Cryptography.SHA256]::Create()
try { $rootHash = [System.BitConverter]::ToString($sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($taskRoot))).Replace('-','').Substring(0,8) }
finally { $sha.Dispose() }

function Get-ProjectTask {
    param([string]$Name, [string]$Runner, [switch]$Legacy)
    $task = Get-ScheduledTask -TaskPath '\' -TaskName $Name -ErrorAction SilentlyContinue
    if (-not $task) { return }
    $file = [regex]::Escape((Join-Path $taskRoot $Runner))
    $actions = @($task.Actions)
    if ($actions.Count -eq 1 -and $actions[0].WorkingDirectory -eq $taskRoot -and
        $actions[0].Arguments -match ('(?:^|\s)-File\s+"' + $file + '"\s*$')) {
        return $task
    }
    # Unsuffixed names were shared by every copy. Ignore another copy's task.
    if (-not $Legacy) { throw "Task $Name does not point to this installation. No changes made." }
}

$taskName = 'Blackboard-AutoSync-' + $rootHash
$existing = Get-ProjectTask $taskName 'scheduled-run.ps1'
$dailyTaskName = 'Blackboard-Daily-2000-CatchUp-' + $rootHash
$dailyTask = Get-ProjectTask $dailyTaskName 'daily-catchup.ps1'
if (-not $dailyTask) {
    $dailyTask = Get-ProjectTask 'Blackboard-Daily-2000-CatchUp' 'daily-catchup.ps1' -Legacy
    if ($dailyTask) { $dailyTaskName = $dailyTask.TaskName }
}
