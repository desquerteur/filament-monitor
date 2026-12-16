# Called only by Build-Installer.ps1 -Test. The test binary redirects both links and HKCU.
[CmdletBinding()]
param([Parameter(Mandatory)][string]$Sandbox, [Parameter(Mandatory)][string]$Version)
$ErrorActionPreference = 'Stop'
$id = Split-Path $Sandbox -Leaf
if ($id -notmatch '^FreeTec test [0-9a-f]{32}$') { throw 'Expected an isolated build sandbox.' }
$app = "$Sandbox\FreeTec Monitor"
$key = "HKCU:\Software\FreeTecInstallerTests\$id"
$shell = New-Object -ComObject WScript.Shell
New-Item -ItemType Directory "$Sandbox\Desktop","$Sandbox\Programs" | Out-Null
$link = "$Sandbox\Desktop\Temperatursensor.lnk"
$old = $shell.CreateShortcut($link)
$old.TargetPath = "$env:SystemRoot\notepad.exe"
$old.Save()
$before = (Get-FileHash $link).Hash

function Run($file, $arguments) {
    $proc = Start-Process -FilePath $file -ArgumentList $arguments -PassThru -WorkingDirectory $Sandbox
    if (!$proc.WaitForExit(30000) -or $proc.ExitCode -ne 0) { throw "$file failed: $($proc.ExitCode)" }
}

Run "$Sandbox\FreeTec-Test.exe" '/S'
if ((Get-ItemProperty $key).DisplayVersion -ne $Version) { throw 'Version registration failed.' }
foreach ($folder in 'Desktop','Programs') {
    $shortcut = $shell.CreateShortcut("$Sandbox\$folder\Temperatursensor.lnk")
    if ($shortcut.IconLocation -notlike "$app\web\thermometer-red.ico,*" -or
        (Get-ItemProperty $key).DisplayName -ne 'Temperatursensor' -or
        (Get-ItemProperty $key).DisplayIcon -ne "$app\web\thermometer-red.ico") { throw 'Incorrect branding.' }
    if ($shortcut.TargetPath -ne "$app\Temperatursensor.exe" -or $shortcut.WorkingDirectory -ne $app -or
        $shortcut.Arguments -or !(Test-Path $shortcut.TargetPath)) { throw "Invalid $folder shortcut." }
}
if (Test-Path "$app\ops") { throw 'Installer unexpectedly supplied ops data.' }
New-Item -ItemType Directory "$app\ops\captures" | Out-Null
Set-Content "$app\ops\captures\keep.bin" 'sample'
Run "$Sandbox\FreeTec-Test.exe" '/S'
# Simulate a legacy installer-owned link with its original recorded timestamp.
foreach ($folder in 'Desktop','Programs') {
    Rename-Item "$Sandbox\$folder\Temperatursensor.lnk" 'FreeTec Monitor.lnk'
}
Set-ItemProperty $key DisplayName 'FreeTec Monitor'
Run "$Sandbox\FreeTec-Test.exe" '/S'
if ((Test-Path "$Sandbox\Desktop\FreeTec Monitor.lnk") -or (Test-Path "$Sandbox\Programs\FreeTec Monitor.lnk") -or
    !(Test-Path "$Sandbox\Programs\Temperatursensor.lnk")) { throw 'Legacy shortcut migration failed.' }
# The worker must reject this basename before attempting a HID read. No valid USB command is sent.
$code = @"
import pathlib, sqlite3, subprocess, sys
from filament_monitor import desktop, usb_probe
root = pathlib.Path(sys.executable).parent.parent
assert root == usb_probe._OPS_ROOT.parent
assert sys.flags.isolated and not any("site-packages" in p for p in sys.path)
assert (root / "web" / "index.html").is_file()
with sqlite3.connect(":memory:") as db:
    assert db.execute("SELECT 1").fetchone() == (1,)
invalid = root / "ops" / "not-a-staging-file.bin"
worker = [sys.executable, "-E", "-S", "-m", "filament_monitor.usb_probe", "--_worker",
          "--confirm-read-config", "--output", str(invalid)]
result = subprocess.run(worker, cwd=root, timeout=10, capture_output=True)
assert result.returncode == 5, result
"@
Set-Content "$Sandbox\probe.py" $code -Encoding ascii
Run "$app\runtime\pythonw.exe" '-E -S -B probe.py'
Run "$app\Uninstall.exe" "/S _?=$app"
if ((Test-Path $key) -or (Test-Path "$Sandbox\Programs\Temperatursensor.lnk") -or
    (Test-Path "$app\Temperatursensor.exe") -or (Test-Path "$app\runtime\pythonw.exe") -or (Test-Path "$app\web") -or
    (Test-Path "$app\filament_monitor") -or (Get-FileHash $link).Hash -ne $before -or
    (Get-Content "$app\ops\captures\keep.bin") -ne 'sample') { throw 'Uninstall or preservation failed.' }
Write-Output 'PASS: isolated install, links, upgrade, embedded worker rejection, uninstall, shortcut restore and ops preservation.'
