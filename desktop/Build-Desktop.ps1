param([Parameter(Mandatory)][string]$WebView2SdkPath)

$ErrorActionPreference = 'Stop'
$sdk = (Resolve-Path -LiteralPath $WebView2SdkPath).Path
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$libraries = Join-Path $sdk 'lib\net462'
$core = Join-Path $libraries 'Microsoft.Web.WebView2.Core.dll'
$forms = Join-Path $libraries 'Microsoft.Web.WebView2.WinForms.dll'
$compiler = Join-Path $framework 'csc.exe'
$executable = Join-Path $PSScriptRoot 'SoundDeck.exe'
$icon = Join-Path (Split-Path -Parent $PSScriptRoot) 'SoundDeck.ico'

& $compiler /nologo /target:winexe /platform:x64 /optimize+ "/out:$executable" "/win32icon:$icon" `
    /reference:System.Net.Http.dll "/reference:$core" "/reference:$forms" (Join-Path $PSScriptRoot 'SoundDeck.cs')
if ($LASTEXITCODE -ne 0) { throw 'SoundDeck desktop build failed.' }
Copy-Item -LiteralPath $core,$forms,(Join-Path $sdk 'runtimes\win-x64\native\WebView2Loader.dll') -Destination $PSScriptRoot -Force
