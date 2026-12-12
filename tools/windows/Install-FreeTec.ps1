# Per-user shortcuts reference the checked-out app, so updates need no copy step.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
$python = & py -3 -c "import sys; assert sys.version_info >= (3,11); print(sys.executable)"
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11+ is required.' }
$windowed = Join-Path (Split-Path $python) 'pythonw.exe'
if (!(Test-Path $windowed)) { throw 'Missing pythonw.exe.' }
$shell = New-Object -ComObject WScript.Shell
foreach ($location in 'Desktop','Programs') {
    $file = Join-Path ([Environment]::GetFolderPath($location)) 'FreeTec Monitor.lnk'
    $link = $shell.CreateShortcut($file)
    if ((Test-Path $file) -and ($link.WorkingDirectory -ne $root -or $link.Arguments -ne '-E -S -m filament_monitor.desktop')) {
        throw "Unrelated shortcut already exists: $file"
    }
    $link.TargetPath = $windowed
    $link.WorkingDirectory = $root
    $link.Arguments = '-E -S -m filament_monitor.desktop'
    $link.Description = 'FreeTec Monitor | USB temperature and humidity'
    $link.IconLocation = "$env:SystemRoot\System32\perfmon.exe,0"
    $link.Save()
    Write-Output $file
}
