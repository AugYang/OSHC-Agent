param([string]$ProjectRoot = (Split-Path $PSScriptRoot))
$ErrorActionPreference = 'Stop'
$dest = Join-Path $env:LOCALAPPDATA 'OSHC-Agent'
$root = $ProjectRoot
New-Item -Type Directory -Force -Path $dest | Out-Null
$zip = Join-Path $dest 'webview.zip'
if (!(Test-Path $zip)) {
    Invoke-WebRequest -UseBasicParsing 'https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.2903.40/microsoft.web.webview2.1.0.2903.40.nupkg' -OutFile $zip
}
if ((Get-FileHash $zip).Hash -ne 'ef128016dd1e51c59178c827ed5b8aa3322c57afa8675d930f8109505542ad74') {throw 'Invalid SDK hash'}
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [IO.Compression.ZipFile]::OpenRead($zip)
try {
    foreach ($item in @('lib/net462/Microsoft.Web.WebView2.Core.dll','lib/net462/Microsoft.Web.WebView2.WinForms.dll','runtimes/win-x64/native/WebView2Loader.dll','LICENSE.txt')) {
        [IO.Compression.ZipFileExtensions]::ExtractToFile($archive.GetEntry($item), (Join-Path $dest ([IO.Path]::GetFileName($item))), $true)
    }
} finally { $archive.Dispose() }
$exe = Join-Path $dest 'OSHC Agent.exe'
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /platform:x64 /codepage:65001 "/out:$exe" "/reference:$dest\Microsoft.Web.WebView2.Core.dll" "/reference:$dest\Microsoft.Web.WebView2.WinForms.dll" "$PSScriptRoot\OSHC.cs"
if ($LASTEXITCODE) {throw 'Build failed'}
[IO.File]::WriteAllText("$dest\project.txt",$root)
$proc = Start-Process $exe -ArgumentList '--check' -WorkingDirectory $dest -PassThru -Wait
if ($proc.ExitCode -ne 0) { throw 'Desktop self-test failed' }
$link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'OSHC Agent.lnk'))
$link.TargetPath = $exe
$link.WorkingDirectory = $dest
$link.Save()
Write-Output 'Verified login window and desktop shortcut'
