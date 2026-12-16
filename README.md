# <img src="web/logo.svg" alt="" width="42" height="42"> Temperatursensor

**Verified USB temperature/humidity capture for a filament box, with local statistics and a responsive dashboard.**

The tested original **FreeTec NC7004-675** is USB HID **1941:8021 / REV 0100**. Its original software and an independent reader agree on the bounded read protocol. Actual captures succeeded and logging advanced without resets, clock/configuration changes, driver replacement or flashing.

## Available and unsupported

| Available | Not established / not implemented |
|---|---|
| Explicit bounded Windows USB reads and foreground collector | Native Wi-Fi or Wi-Fi provisioning |
| Persistent SQLite capture history and selected-page statistics | Original timestamps for the captured samples |
| Responsive dashboard, verified on a real Android phone over USB/PC bridge | Wireless phone access |
| Sanitized JSONL capture-history export | Firmware backup, flashing, image or recovery |
| Separate UTC CSV archive and vendor-file normalization | Firmware installer |
| Signed automatic Windows app updates and a separate CLI release checker | Paid CI, cloud dependency or autostart |

Interactive USB graphs show exact values and estimate offline sample times from consecutive records and their logging interval. **Geschätzt / Est.** marks an estimate; **PC** marks when the PC first saw the record. Exact sample times remain unknown; see [observation and retention semantics](docs/usage.md#interactive-usb-observation-graphs). An optional authenticated private-WLAN bridge is prepared; physical Wi-Fi verification is pending, and the wired dashboard does not depend on it.

**USB-read time is not measurement time.** USB history stays separate from the timestamped live/demo CSV datasets. Page statistics cover the selected storage page, not the complete logger history; overlapping captures are not pooled into misleading averages.

## Temperatursensor for Windows

**[Download the Windows x64 installer](https://github.com/desquerteur/filament-monitor/releases/latest)**. Choose the Setup EXE, not the source archive. See [installation and verification](docs/installer.md). Windows needs Chrome or Edge; Python is bundled. This per-user setup (no Authenticode certificate) does not add a service or boot startup. Releases are built locally from the reviewed source, not via paid Actions. The installer regenerates the Windows icon from [the logo](web/logo.svg) on each build. [Logo and upgrade details](docs/installer.md#identity-and-upgrades).

**Automatic app updates:** Install 1.0.6 or newer once. The Windows app checks GitHub on launch and daily while open, downloads only stable upgrades, verifies a detached signature and installs on normal exit after USB work finishes. Disable **Automatic app updates** at the bottom of the dashboard to cancel a pending update and stop future checks. No readings are sent. See [update and signing details](docs/installer.md#automatic-app-updates).

**Window startup:** The installed launcher checks that the window actually appears or reports why it could not be shown. See [startup troubleshooting](docs/installer.md#starting-the-app).

**Start fresh:** the desktop dashboard can clear the PC USB archive with confirmation. This does **not** erase device memory. See [clearing history and battery logging](docs/usage.md#clearing-history-and-battery-logging).

**Development alternative:** With Python 3.11+ (including py and pythonw) and Chrome or Edge installed, run
`pwsh -File tools/windows/Install-FreeTec.ps1` from this checkout. Open **Temperatursensor** from Start or the desktop. The shortcuts run this checkout directly, so source updates apply on reopening without a separate build. Reinstall after moving the folder. Delete both shortcuts to remove the integration; this does not delete the archive.

Opening the app starts one read-only collector and the loopback dashboard on 127.0.0.1:8766. Close the window to stop both after any pending read. Do not start a parallel CLI collector. There is no boot startup, firewall change or Wi-Fi bridge. The app uses a dedicated local browser profile under %LOCALAPPDATA%/FilamentMonitor/WindowProfile, not your personal profile.

The desktop app remembers German or English and opens on the last 24 hours. Six rolling ranges up to one year use the PC archive; the plotted subset preserves both channels’ extrema and statistics cover the full selection. It reads at startup, every 60 seconds after success and on detected USB changes. **Erneut versuchen** requests a fresh read, not just a chart refresh. If USB is missing, saved data stays visible with the last PC read and a retry notice. A successful read does not prove a new measurement. The main chart shows statistics for the chosen observations; USB page shows address order, including records without known times.

## Start on Windows

Python **3.11+** and a modern browser are required. No runtime third-party packages are needed.

Read-only dashboard, without opening USB:

```powershell
py -3 -m filament_monitor serve
```

Open **http://127.0.0.1:8766** on this PC. Collect in a second terminal:

```powershell
py -3 -m filament_monitor capture-usb --watch --interval 60
```

Or combine both with PowerShell 7:

```powershell
pwsh -NoProfile -File tools/windows/Start-Monitor.ps1 -CollectUsb
```

Ctrl+C stops the foreground session and its owned collector. Without `-CollectUsb`, the helper does not acquire data. Stop the agent-started background instance safely:

```powershell
pwsh -NoProfile -File tools/windows/Stop-Monitor.ps1
```

The service is **loopback-only**. No firewall/router exposure, Tailscale/hosts modification or autostart is required. Choose another free port rather than stopping unrelated services.

## History and exports

Database: `%LOCALAPPDATA%/FilamentMonitor/readings.sqlite3`, outside Git. Private raw captures: ignored `ops/captures/`. Sanitized history remains in SQLite.

```powershell
py -3 -m filament_monitor capture-usb
py -3 -m filament_monitor export-usb-snapshots C:\path\usb-history.jsonl
py -3 -m filament_monitor import C:\path\measurements.csv --kind live
py -3 -m filament_monitor export C:\path\live-backup.csv --kind live
```

JSONL exports all sanitized USB captures, oldest host observation first, leaving sample times null. CSV exports only its selected live/demo archive. Existing outputs are never overwritten. Synthetic/public examples must stay demo.

Existing UTF-16 DataLogger table exports can be normalized offline:

```powershell
py -3 tools/normalize_vendor_csv.py INPUT.csv OUTPUT.csv --timezone Europe/Berlin --kind live
```

Supply the actual recording timezone, not a guess. See [usage](docs/usage.md).

## Mobile access and preview

A real **Galaxy S20 FE** displayed actual statistics through a temporary USB-to-PC-loopback mapping. This is a **PC bridge**, not Wi-Fi in the sensor. Wireless access has not been configured or verified. The phone's own loopback address does not reach this PC without a bridge.

Dated verification captures (9 December 2026), with empty databases and no fabricated measurements:

<p>
  <img src="docs/assets/dashboard-desktop.png" alt="Desktop dashboard without saved data" width="72%">
  <img src="docs/assets/dashboard-mobile.png" alt="Mobile dashboard separating USB captures and CSV archive" width="24%">
</p>

These are historical verification evidence, not a live mirror. The actual UI is served directly from source; there is no separately copied frontend build.

## Documentation

- [Usage, collection, CSV/JSONL, API and troubleshooting](docs/usage.md)
- [Architecture](docs/architecture.md)
- [Hardware evidence](docs/hardware.md)
- [Bounded USB protocol and excluded operations](docs/usb-read-protocol.md)
- [Security, backups and recovery](docs/security-recovery.md)
- [Verification](docs/verification.md)
- [Roadmap](docs/roadmap.md)
- [Design system](style.md)

## Development

```powershell
py -3 -m unittest discover -s tests -v
pwsh -NoProfile -File tests/test_windows_tools.ps1
node --check web/app.js
```

**106 Python tests**, six mocked Windows release cases, responsive browser checks and actual device/phone checks passed. Tests use synthetic fixtures and never open USB. Personal measurements, raw captures, identifiers, credentials and vendor binaries stay outside Git.

The [release checker](tools/windows/Check-Updates.ps1) reads metadata only; it is not an installer. No compatible firmware image or safe recovery route is established, so destructive updating is intentionally absent. Code/docs are English, with documentation structure inspired by coscar-OS rather than inherited feature claims.
