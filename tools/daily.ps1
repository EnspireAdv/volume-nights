<#
Lets this computer do the daily reading by itself: puts what Python needs into work\venv, tries everything out the way Windows will
start it, and leaves a task in the Task Scheduler of Windows.

    powershell -ExecutionPolicy Bypass -File tools\daily.ps1 once     the next time it is five in the morning
    powershell -ExecutionPolicy Bypass -File tools\daily.ps1 daily    every morning until the last one named in daily.py
    powershell -ExecutionPolicy Bypass -File tools\daily.ps1 off      takes the task away

It needs Python 3.9 or newer, and a git that may push here. The computer may sleep, Windows wakes it up where its power settings
allow that. If it was off at five, the reading starts after the next sign-in of the same day.
#>
param([Parameter(Mandatory = $true)] [ValidateSet("once", "daily", "off")] [string] $When)

$ErrorActionPreference = "Stop"
$name = "Volume nights"
if ($When -eq "off") {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    "The task is gone, nothing starts by itself any more."
    exit
}

$root = Split-Path $PSScriptRoot
$scripts = Join-Path $root "work\venv\Scripts"
$log = Join-Path $root "work\log.txt"
if (-not (Test-Path "$scripts\pythonw.exe")) {
    $python = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }
    & $python -m venv (Join-Path $root "work\venv")
}
& "$scripts\python.exe" -m pip install -q --disable-pip-version-check -r "$PSScriptRoot\requirements.txt"
if ($LASTEXITCODE) { throw "Python's packages could not be installed" }

function Save-Task([string] $Arguments, [hashtable] $Start = @{}) {
    $action = New-ScheduledTaskAction -Execute "$scripts\pythonw.exe" -Argument "-X utf8 $Arguments" -WorkingDirectory $root
    $settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 4)
    $about = "Reads what is on in every place of the app and puts it on github.com/EnspireAdv/volume-nights. To stop it: tools\daily.ps1 off"
    Register-ScheduledTask -TaskName $name -Description $about -Action $action -Settings $settings @Start -Force | Out-Null
}

# The try: only Monterey, and nothing leaves this computer.
$before = @(Get-Content $log -ErrorAction SilentlyContinue)[-1]
Save-Task "tools\daily.py --try"
Start-ScheduledTask -TaskName $name
$patience = (Get-Date).AddMinutes(20)
do {
    Start-Sleep -Seconds 3
    $now = @(Get-Content $log -ErrorAction SilentlyContinue)[-1]
} until ($now -ne $before -or (Get-Date) -gt $patience)
Unregister-ScheduledTask -TaskName $name -Confirm:$false
if ($now -eq $before -or $now -notlike "*git may push*") { throw "The try did not work, so nothing is planned: $now" }
$now

$first = (Get-Date).Date.AddHours(5)
if ($first -lt (Get-Date)) { $first = $first.AddDays(1) }
Push-Location $PSScriptRoot
$last = if ($When -eq "once") { $first.Date } else { [datetime] (& "$scripts\python.exe" -c "import daily; print(daily.LAST)") }
Pop-Location
$clock = if ($When -eq "once") { New-ScheduledTaskTrigger -Once -At $first } else { New-ScheduledTaskTrigger -Daily -At $first }
$signin = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$signin.Delay = "PT3M"
foreach ($trigger in $clock, $signin) {
    $trigger.StartBoundary = $first.ToString("s")
    $trigger.EndBoundary = $last.AddDays(1).AddSeconds(-1).ToString("s")
}
try { Save-Task "tools\daily.py" @{ Trigger = $clock, $signin } }
catch {
    "Windows does not let this account start it at the sign-in, so it starts by the clock alone."
    Save-Task "tools\daily.py" @{ Trigger = $clock }
}

"The next reading starts at $((Get-ScheduledTaskInfo -TaskName $name).NextRunTime), the last one on $($last.ToString('yyyy-MM-dd'))."
$wake = [regex]::Matches((powercfg /query SCHEME_CURRENT SUB_SLEEP RTCWAKE) -join " ", "0x[0-9a-fA-F]{8}")
if ($wake.Count -and $wake[0].Value -ne "0x00000001") { "This computer's power settings keep tasks from waking it up. If it sleeps at five, the reading starts when it is used again." }
