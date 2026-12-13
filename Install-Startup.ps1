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
$desktop = Join-Path $PSScriptRoot 'desktop\SoundDeck.exe'
if (Test-Path -LiteralPath $desktop -PathType Leaf) {
    $shell = New-Object -ComObject WScript.Shell
    $tray = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Startup')) 'SoundDeck Tray.lnk'))
    $tray.TargetPath = $desktop
    $tray.Arguments = '--tray'
    $tray.WorkingDirectory = $PSScriptRoot
    $tray.Description = 'Start SoundDeck in the system tray and restore floating widgets.'
    $tray.Save()
}
if (-not $NoStart) { Start-ScheduledTask -TaskName $taskName }
