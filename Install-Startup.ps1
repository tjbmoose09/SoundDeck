param([string]$Python=(Get-Command python.exe -ErrorAction Stop).Source,[switch]$NoStart)
$ErrorActionPreference = 'Stop'
$taskName = 'SoundDeck'
$pythonw = Join-Path (Split-Path -Parent $python) 'pythonw.exe'
$launcher = Join-Path $PSScriptRoot 'launch.pyw'
if (-not (Test-Path -LiteralPath $pythonw -PathType Leaf)) {
    throw 'SoundDeck requires a Windows Python installation with pythonw.exe.'
}

$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $pythonw -Argument ('-B "{0}"' -f $launcher) -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings `
    -Description 'Hosts SoundDeck for the signed-in Windows audio session.' -Force | Out-Null
if (-not $NoStart) { Start-ScheduledTask -TaskName $taskName }
