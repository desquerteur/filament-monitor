# Filament Monitor

**Local temperature and humidity statistics for a filament box — without guessing the hardware.**

A Python/SQLite foundation with a responsive browser dashboard, explicit live/demo data separation, CSV import/export and Windows helpers. No runtime third-party packages, cloud account or paid service is required. The dashboard reads stored measurements; it does not silently open USB. Separate, explicitly invoked original-FreeTec probes have been tested on the actual device.

## What works, what does not

| Available | Not implemented / blocked |
|---|---|
| Validated UTC CSV import and persistent SQLite storage | Automatic timestamped sensor collection: not yet integrated |
| Latest readings, temperature/humidity charts and min/mean/max | Phone access over LAN: server intentionally loopback-only |
| CSV export and offline vendor-export normalization | Wi-Fi setup: radio capability unverified |
| Mobile-friendly, dependency-free dashboard | Firmware backup, flashing or recovery: prerequisites unknown |
| Read-only Windows inventory and GitHub release checker | Automatic software/firmware installation |

The photographed product is **FreeTec NC7004-675 (3 V CR2032)**. A controlled USB unplug/replug on 9 December 2026 correlated it with **1941:8021 / REV 0100**. Its acquisition protocol is not yet verified; the open-source V2 reader targets a different ID. Do not install guessed drivers, reset, flash, or run weather-station test tools. See [hardware evidence](docs/hardware.md).

## See it

Dated verification captures (9 December 2026) with an empty isolated database; no fabricated live measurements:

<p>
  <img src="docs/assets/dashboard-desktop.png" alt="Desktop dashboard with no live readings" width="72%">
  <img src="docs/assets/dashboard-mobile.png" alt="Mobile dashboard with no live readings" width="24%">
</p>

## Start locally on Windows

Prerequisites: Python 3.11+ and a modern browser. Windows validation used Python 3.13.17. Run from this checkout:

```powershell
py -3 -m filament_monitor serve
```

Open **http://127.0.0.1:8766** on this PC. Stop with **Ctrl+C**. The first run creates a database outside the repository. Empty charts are correct until genuine measurements are imported. Port 8765 may belong to another application; do not stop unrelated services.

Alternative Windows launcher:

```powershell
.\tools\windows\Start-Monitor.ps1
```

No install, firewall change, autostart, USB access or network exposure is performed. A phone cannot reach this PC's loopback address; mobile layout support is not yet a phone network deployment.

## Bring measurements in

Already-normalized CSV:

```powershell
py -3 -m filament_monitor import C:\path\measurements.csv --kind live
py -3 -m filament_monitor export C:\path\live-backup.csv --kind live
```

For an existing FreeTec/DataLogger table export, normalize offline first:

```powershell
py -3 tools/normalize_vendor_csv.py C:\path\vendor-export.csv C:\path\normalized.csv --timezone Europe/Berlin --kind live
py -3 -m filament_monitor import C:\path\normalized.csv --kind live
```

Use the timezone the logger actually recorded, not a guess. Synthetic/public test data must use `--kind demo`; demo rows never become live dashboard readings. Preserve the original file. Vendor export compatibility and DST handling are described in [usage](docs/usage.md). This workflow does not install or run the vendor application.

## Documentation

- [Usage: CLI, CSV, API and troubleshooting](docs/usage.md)
- [Architecture and data boundaries](docs/architecture.md)
- [Hardware identification and protocol research](docs/hardware.md)
- [Verified bounded USB-read protocol and safety limits](docs/usb-read-protocol.md)
- [Security, backups and recovery](docs/security-recovery.md)
- [Verification record](docs/verification.md)
- [Roadmap and hardware gates](docs/roadmap.md)
- [UI design specification](style.md)

## Windows helpers

```powershell
.\tools\windows\Get-DeviceInventory.ps1
.\tools\windows\Check-Updates.ps1
```

Inventory reads PnP metadata, not sensor values. The release checker requires authenticated GitHub CLI access and only reads metadata for the intended repository. It does not download, install, update or flash software. There may be no published release yet.

## Development and verification

```powershell
py -3 -m unittest discover -s tests -v
pwsh -NoProfile -File tests/test_windows_tools.ps1
```

The [verification record](docs/verification.md) separates automated checks, browser checks and hardware limitations. The foundation was checked with 21 Python tests, six mocked Windows release cases, a real launcher smoke test, responsive browser checks and a 491-row public vendor sample kept strictly demo. These checks do **not** certify the physical logger or firmware.

Code and documentation are English. Documentation structure takes inspiration from coscar-OS, not its features or platform claims. UI assets are served directly from this checkout, so no separately copied frontend build needs synchronization. Update source/docs together; no paid CI or external publication is required to run tests locally.
