# Temperatursensor for Windows

## Install or update

Use the **x64 Setup EXE** and matching `.sha256` file from the same authorized
release, not a source archive. Setup has no Authenticode certificate. Verify the SHA-256
against the trusted release before running it. Do not disable Windows security
checks. The target is Windows 10/11 x64 with Chrome or Edge already installed.
There is no system Python, Git, driver installer or network requirement for setup.

1. Close the monitor and stop any separate command-line collector.
2. Run `Temperatursensor-1.0.9-x64-Setup.exe` as the current user. Setup places
   the program in `%LOCALAPPDATA%\Programs\FreeTec Monitor`.
3. Open **Temperatursensor** from the Start menu or desktop. The app uses
   a separate browser profile and a local dashboard on port 8766. Opening
   a second shortcut asks the existing window to come forward.
4. Close the window to stop polling. Allow an active USB read to finish
   before updating. Setup does not launch the monitor, install a service,
   create a scheduled task or add a login startup entry.

For silent installation in PowerShell, from the download directory:

```powershell
$file = '.\Temperatursensor-1.0.9-x64-Setup.exe'
$expected = (Get-Content "$file.sha256" -Raw).Split(' ')[0]
if ((Get-FileHash $file -Algorithm SHA256).Hash -ne $expected) { throw 'Checksum mismatch.' }
$p = Start-Process $file -ArgumentList '/S' -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Setup failed: $($p.ExitCode)" }
```

## Starting the app

Start and desktop links now open Temperatursensor.exe in the program folder.
The launcher watches for the window or an error for up to 32 seconds. If
Windows keeps the app in the background, select Temperatursensor with Alt+Tab.
A second launch restores a minimized window and moves an unreachable title bar
to the primary work area. If the previous process is still finishing a read,
wait about two minutes and try again. A setup-in-progress message means you
should wait for installation to finish. No readings need to be cleared.

If an old taskbar pin has a missing icon or still points at pythonw.exe,
unpin only that shortcut and pin the upgraded Temperatursensor from Start.
The program never terminates other browsers or resets their profiles.
No DNS lookup is needed to bind the loopback dashboard. An update check can
still wait for a network connection independently of the USB reader.

## Automatic app updates

Versions up to 1.0.5 require one manual upgrade. Starting with 1.0.6, the installed
Windows app checks the public GitHub Releases API at launch and every 24 hours
while open until an update is ready. This is on by default. GitHub receives the
usual network request (including IP address), not measurements, device IDs or
credentials. The app keeps collecting offline. A failed check is retried at
the next launch or daily check. No background service runs between sessions.

In **Settings** (gear icon; dashboard footer in 1.0.6–1.0.8), **Automatic app updates** / **Automatische
App-Updates** shows the installed version and status. Turn it off to cancel
a staged update and stop checking; turning it on starts a check immediately.
An in-flight request may finish but cannot schedule installation after cancellation.
For an offline first launch, create an empty file named `updates.disabled` in
`%LOCALAPPDATA%\FilamentMonitor` before starting the app. Source checkouts,
CLI servers and bridge clients do not control or run updates.

When a version is ready, close the window normally. The app finishes any active
USB read before handing off to setup. Allow setup to finish before reopening.
If you close during download, the next launch checks again. A failed installation
can require a manual reinstall from the release page. There is no automatic
rollback. Leave the measurements folder intact. No firmware is changed.

## Uninstall and retained data

Use **Settings → Apps → Installed apps → Temperatursensor → Uninstall**.
The uninstaller removes the bundled program, not the logger's memory,
the database and browser profile in `%LOCALAPPDATA%\FilamentMonitor`, or
raw captures in the installation's `ops\` folder. A checkout's separate
`ops\` folder is never packaged or migrated. The installed and development
apps use the same per-user database and collector lock. Uninstalling or
reinstalling is **not** a recording reset.

If an existing development shortcut was replaced on first install, setup
keeps it in `previous-Temperatursensor-Desktop.lnk` or `previous-Temperatursensor-Programs.lnk` in the
installation directory. Uninstall restores it if the installed shortcut
still has its original write time. A modified link or a retained backup
may need manual review. The development-only `Install-FreeTec.ps1`
creates links into a checkout; it does not install this release.

## Identity and upgrades

Version 1.0.5 renames the app in place. Setup retains the legacy program
directory, uninstall key, single-instance event and archive path. It removes
old desktop and Start links only if their recorded write times still match.
Backups of earlier checkout links remain private and are not reactivated
under the new name. No logger reset or manual import is needed. The first launch indexes existing
USB snapshots without changing their readings.

The new red thermometer mark was designed for Temperatursensor from an
AI-generated concept. Its source is `web/logo.svg`. The radiating lines
are a graphic motif, not a claim that the logger has a Wi-Fi radio.
The build automatically renders the Windows and browser icon from that SVG;
`node tools/windows/Build-Icon.cjs --check` verifies the checked-in frames.

## Build and verify

With Node.js, Playwright and its Chromium available for SVG export,
from the repository root on x64 Windows with PowerShell 7, close the monitor and run:

```powershell
pwsh -NoProfile -File tools/windows/Build-Installer.ps1 -Test
```

The version comes from `pyproject.toml`. The build reads the allowlisted
application modules and dashboard assets directly from the working tree;
no developer data or previous installation is copied. Update the allowlist
when adding runtime files. Build from the reviewed release revision and
publish the generated release files in `dist\` together. Rebuild whenever the
source changes; the installed snapshot does not follow a checkout.

Official releases add `-SignUpdate` to the build command on the signing PC.
The build compiles the helper with the Windows .NET Framework x64 compiler,
derives VERSION from the project version, signs the finished installer using
a non-exportable current-user Windows CNG key and verifies the result before
publication. Publish Setup EXE, .exe.sha256 and .exe.sig together on a stable
GitHub release tagged vMAJOR.MINOR.PATCH. Never publish an unsigned rebuild
as an automatic update. If the key is lost, distributing a replacement trust
anchor requires a manual installation. A normal contributor build needs no key.

The first build downloads the [CPython 3.14.11 embeddable x64 distribution](https://www.python.org/downloads/release/python-31411/)
and [NSIS 3.11 portable ZIP](https://sourceforge.net/projects/nsis/files/NSIS%203/3.11/).
Both archives are cached in `build\installer` and SHA-256 checked on
each build. No compiler is installed globally. The Python license ships
in `runtime\LICENSE.txt`. An isolated `python314._pth` locates the packaged
modules independently of the current directory and system packages. The
windowed interpreter can also spawn the bounded USB worker via
`sys.executable -E -S -m filament_monitor.usb_probe`.

`-Test` first compiles a separate installer with redirected temporary
install and shortcut directories and a unique test key under HKCU. It checks
install, version, both shortcuts, reinstall, SQLite and desktop imports,
an invalid worker output rejected before HID access, uninstall, restoration
of a prior link and preservation of a dummy capture. It does not open a
monitor window or read the logger. Before release, separately verify the
actual installed shortcut, single-instance behavior, USB capture, saved
history without the logger and shutdown on the target PC.
