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
    $file = Join-Path ([Environment]::GetFolderPath($location)) 'Temperatursensor.lnk'
    $link = $shell.CreateShortcut($file)
    if ((Test-Path $file) -and ($link.WorkingDirectory -ne $root -or $link.Arguments -ne '-E -S -m filament_monitor.desktop')) {
        throw "Unrelated shortcut already exists: $file"
    }
    $link.TargetPath = $windowed
    $link.WorkingDirectory = $root
    $link.Arguments = '-E -S -m filament_monitor.desktop'
    $link.Description = 'Temperatursensor | Temperatur und Luftfeuchtigkeit über USB'
    $link.IconLocation = "$root\web\thermometer-red.ico,0"
    $link.Save()
    $old = Join-Path ([Environment]::GetFolderPath($location)) 'FreeTec Monitor.lnk'
    if (Test-Path $old) {
        $prior = $shell.CreateShortcut($old)
        if ($prior.WorkingDirectory -eq $root -and $prior.Arguments -eq $link.Arguments) {
            Remove-Item -LiteralPath $old
        }
    }
    Write-Output $file
}
