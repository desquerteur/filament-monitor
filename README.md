# <img src="web/logo.svg" alt="" width="42" height="42"> Temperatursensor

Track temperature and humidity in your filament box with a **FreeTec NC7004-675** USB logger. Readings stay on your Windows PC, so you can review them even when the logger is unplugged.

[![Latest release](https://img.shields.io/github/v/release/desquerteur/filament-monitor?label=Windows%20x64&color=b42332)](https://github.com/desquerteur/filament-monitor/releases/latest)
**[Download the Windows installer](https://github.com/desquerteur/filament-monitor/releases/latest)** · [Installation guide](docs/installer.md) · [What changed](CHANGELOG.md)

Windows 10 or 11 (x64) with Chrome or Edge. Python is bundled. Choose the file ending in **-x64-Setup.exe**, not the source archive. The installer has no Windows Authenticode signature. [Verify its SHA-256](docs/installer.md#install-or-update) before running it.

![Temperatursensor desktop dashboard showing temperature and humidity trends with synthetic sample data](docs/dashboard-112.png)

*Version 1.0.12 with sample data.*

## First reading

1. Connect the logger over USB and open **Temperatursensor** from Start or the desktop.
2. The dashboard opens on the last 24 hours. Choose a period from one hour to one year, then zoom in to inspect a change. Longer histories build up through regular USB imports.
3. Export the selected period as CSV to keep every reading, not just the points drawn on screen. Display offsets affect only the USB chart and its statistics. The CSV, original readings and logger stay unchanged.

Select the **gear** at the top right to open the **Settings** tab for language, appearance, display offsets, updates and history controls. Select **Back to chart** to return. Scroll over the chart to zoom around a reading, or use the **+** and **−** keys. Select the same period again to reset. If the logger is missing, the app keeps your history visible. Reconnect it or select **Retry** to request a fresh read.

> **How to read the times:** **Est. / Geschätzt** marks a sample time estimated from consecutive records and the logging interval. **PC** marks when the PC first saw the record. Neither is an exact sensor timestamp. [How offline readings are reconstructed](docs/usage.md#interactive-usb-observation-graphs)

## Windows app

Setup installs for your account without adding a service or a startup entry. The app reads at launch, one or five minutes after a successful read (**Settings → PC USB reads**, default one minute; does not change the logger) and on detected USB changes. A successful read does not necessarily mean a new measurement.

**Local server unavailable?** The dashboard keeps the last chart and retries automatically. If it stays offline, open the Temperatursensor shortcut again. The offline message lets you copy the log path even without a connection. [Recovery and local diagnostics](docs/diagnostics.md)

**CSV files:** Use **Import CSV** in the Windows app to preview a USB export, an original FreeTec table or a normalized archive. Confirm once to see the imported series on the chart. Switch back to **USB** without changing the logger. Use **Excel (DE)** for German Excel or **CSV** for the standard format. [Formats and duplicate handling](docs/usage.md#import-csv-in-the-windows-app)

**App updates (since 1.0.11):** In **Settings**, select **Check & install** to check for a newer stable version and install it in one step. If a notice already shows a new version, select **Update now**. The app verifies the download, waits for USB work to finish and reopens after installation. Optional notifications check GitHub for release information only. Closing the window alone never starts an update. [Updating from an older version or turning off notices](docs/installer.md#app-updates)

**Window startup:** The installed launcher checks that the window actually appears or reports why it could not be shown. See [startup troubleshooting](docs/installer.md#starting-the-app).

**Start fresh:** the desktop dashboard can clear the PC USB archive with confirmation. This does **not** erase device memory. See [clearing history and battery logging](docs/usage.md#clearing-history-and-battery-logging).

Opening the app starts one read-only collector and the loopback dashboard on 127.0.0.1:8766. Close the window to stop both after any pending read. Do not start a parallel CLI collector. There is no boot startup, firewall change or Wi-Fi bridge. The app uses a dedicated local browser profile under %LOCALAPPDATA%/FilamentMonitor/WindowProfile, not your personal profile.

## Hardware and data

[Printable box-wall cradle for the logger](hardware/mount/README.md) — measure your unit before printing. Fit has been checked in CAD only.

The tested **FreeTec NC7004-675** identifies as USB HID **1941:8021 / REV 0100**. The original software and an independent reader agree on the [bounded read protocol](docs/usb-read-protocol.md). Verified reads required no reset, clock change, driver replacement or firmware flash. The app does not provision Wi-Fi, back up firmware or install firmware.

- **History** uses the PC archive. Charts retain peaks from both channels; statistics cover the entire selected period.
- **USB page** shows records in address order, including records without known times. Statistics cover that page only, not overlapping captures pooled together.
- **Live and demo CSV archives** are separate from USB history. A USB read time is not a measurement time.

## Run from source on Windows

Python **3.11+** and a modern browser are required. No runtime third-party packages are needed.

**Development alternative:** With Python 3.11+ (including py and pythonw) and Chrome or Edge installed, run
`pwsh -File tools/windows/Install-FreeTec.ps1` from this checkout. Open **Temperatursensor** from Start or the desktop. The shortcuts run this checkout directly, so source updates apply on reopening without a separate build. Reinstall after moving the folder. Delete both shortcuts to remove the integration; this does not delete the archive.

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

JSONL exports all sanitized USB captures, oldest host observation first, leaving sample times null. The CLI export command writes only its selected live/demo archive. Use the dashboard for a CSV of USB readings from the selected period. Existing outputs are never overwritten. Synthetic/public examples must stay demo.

Existing UTF-16 DataLogger table exports can be normalized offline:

```powershell
py -3 tools/normalize_vendor_csv.py INPUT.csv OUTPUT.csv --timezone Europe/Berlin --kind live
```

Supply the actual recording timezone, not a guess. See [usage](docs/usage.md).

## Mobile access and preview

A real **Galaxy S20 FE** displayed actual statistics through a temporary USB-to-PC-loopback mapping. This is a **PC bridge**, not Wi-Fi in the sensor. Wireless access has not been configured or verified. The phone's own loopback address does not reach this PC without a bridge.

<details>
<summary>CSV preview and narrow-screen layout (1.0.12, sample data)</summary>

<p>
  <img src="docs/csv-preview-112.png" alt="Previewing a FreeTec table with a duplicate reading" width="72%">
  <img src="docs/mobile-112.png" alt="Temperature and humidity chart on a narrow screen" width="24%">
</p>

These are versioned test captures, not live readings. To reproduce them,
set <code>FREETEC_TEST_SHOTS</code> to a scratch directory and run
<code>node tests/web_history.cjs --updates</code> and
<code>node tests/web_history.cjs --csv</code> with Playwright installed.

</details>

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

See [verification](docs/verification.md) for browser and hardware checks. Automated tests use synthetic fixtures and never open USB. Personal measurements, raw captures, identifiers, credentials and vendor binaries stay outside Git.

The [release checker](tools/windows/Check-Updates.ps1) reads metadata only; it is not an installer. No compatible firmware image or safe recovery route is established, so destructive updating is intentionally absent. Code/docs are English, with documentation structure inspired by coscar-OS rather than inherited feature claims.

### Prepare release notes

Add a section to [CHANGELOG.md](CHANGELOG.md) using `## MAJOR.MINOR.PATCH · Title · YYYY-MM-DD`, a short summary and level-three headings for changes. Use relative `docs/` paths for sample screenshots. After the [signed installer build](docs/installer.md#build-and-verify), run:

```powershell
pwsh -NoProfile -File tools/windows/New-ReleaseNotes.ps1
```

The local script reads the version from `pyproject.toml`, checks the EXE against its checksum and checks for the updater signature file. The signed build verifies the signature itself. The script prints a title and renders the [template](docs/release-template.md) to `ops/release-notes/vMAJOR.MINOR.PATCH.md` with links pinned to that tag. It does not publish. Rerun after changing the build or changelog. To regenerate historical notes, pass `-Version 1.0.7 -AssetDirectory <folder>` with the original release assets.
