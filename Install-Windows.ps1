param([switch]$NoStartup,[switch]$NoStart,[switch]$NoShortcut,[string]$Python='python.exe')
$ErrorActionPreference='Stop'
& $Python -c "import sys,struct;sys.exit(0 if sys.version_info[:2]==(3,13) and struct.calcsize('P')==8 else 1)"
if ($LASTEXITCODE) { throw 'Install 64-bit Python 3.13 and run the installer again.' }
$dir=Join-Path $env:LOCALAPPDATA 'Programs\SoundDeck'
New-Item -ItemType Directory -Path $dir -Force | Out-Null
foreach ($name in 'desktop','web','notices') {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $dir -Recurse -Force
}
$oldPlayer=Join-Path $dir 'web\youtube.js'
if (Test-Path -LiteralPath $oldPlayer -PathType Leaf) { Remove-Item -LiteralPath $oldPlayer }
Get-ChildItem -LiteralPath $PSScriptRoot -File | Where-Object { $_.Extension -in '.py','.pyw','.ico' -or $_.Name -in 'requirements.txt','Install-Startup.ps1' } | Copy-Item -Destination $dir -Force
$venv=Join-Path $dir 'venv'
& $Python -m venv $venv
if ($LASTEXITCODE) {throw 'Python environment setup failed.'}
$runtime=Join-Path $venv 'Scripts\python.exe'
& $runtime -m pip install --disable-pip-version-check -r (Join-Path $dir 'requirements.txt')
if ($LASTEXITCODE) {throw 'Dependency installation failed.'}
$desktop=Join-Path $dir 'desktop\SoundDeck.exe'
if (-not $NoShortcut) {
    $shell=New-Object -ComObject WScript.Shell
    $shortcut=$shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Programs')) 'SoundDeck.lnk'))
    $shortcut.TargetPath=$desktop
    $shortcut.WorkingDirectory=$dir
    $shortcut.IconLocation=Join-Path $dir 'SoundDeck.ico'
    $shortcut.Save()
}
if (-not $NoStartup) { & (Join-Path $dir 'Install-Startup.ps1') -Python $runtime -NoStart:$NoStart }
if (-not $NoStart) { Start-Process -FilePath $desktop }
Write-Output "SoundDeck installed in $dir"
