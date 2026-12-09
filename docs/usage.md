# Usage reference and guides

Run all commands from the repository root. Windows examples use `py -3`; on another system use the corresponding Python 3 interpreter. The foundation requires Python 3.11+; cross-platform runtime validation is not claimed.

## CLI

```powershell
py -3 -m filament_monitor --help
py -3 -m filament_monitor serve --host 127.0.0.1 --port 8766
py -3 -m filament_monitor --db C:\path\readings.sqlite3 import C:\path\input.csv --kind live
py -3 -m filament_monitor --db C:\path\readings.sqlite3 export C:\path\output.csv --kind live
```

`--db` is a global option and belongs before the subcommand. Default database: `%LOCALAPPDATA%/FilamentMonitor/readings.sqlite3` on Windows, with a home-directory fallback under `~/.local/share/filament-monitor`. The server binds to loopback only; changing `--host` is not a supported LAN-enablement route. Stop with Ctrl+C. Export refuses an existing output file.

Imports are limited to 20 MiB and 100,000 rows. Validation failure rolls back the complete import. **Reimport is not idempotent:** duplicate rows are retained and change counts/averages. Keep an import log or use a fresh database for repeated experiments.

## Normalized CSV

UTF-8 comma-delimited CSV with these columns:

| Column | Meaning |
|---|---|
| `timestamp` | ISO 8601 UTC datetime, including `T` and `Z` or `+00:00` |
| `temperature_c` | Finite Celsius number; software validation range -80 to 150 |
| `humidity_pct` | Finite relative humidity percentage, 0 to 100 |
| `source` | Nonempty provenance label, maximum 128 characters; no controls or spreadsheet-formula prefix |
| `kind` | Optional on import; if present must equal explicit `--kind live` or `--kind demo` |

The software's broad temperature range is **not the attached sensor's rated range**. Missing values are rejected, not replaced with zero. Unknown/duplicate columns and mismatched row lengths are rejected. Export includes all five columns, newest first.

Synthetic example only — import with `--kind demo`:

```csv
timestamp,temperature_c,humidity_pct,source,kind
2026-12-09T12:00:00Z,22.0,35.0,synthetic-example,demo
2026-12-09T12:05:00Z,22.2,34.0,synthetic-example,demo
```

`live` means the operator classified the file as actual measurements. It does not prove a USB connection, calibrated accuracy or freshness.

## Normalize an existing vendor export

The [official FreeTec FAQ](https://www.free-tec.de/USB-Temperatur-REF-70043-919.shtml) documents CSV export from **table view**, not graph view. Export must already exist: no hardware reader or vendor installer is run by our converter.

The converter supports the tab-delimited DataLogger-style columns `Nummer`, `Aufzeichnungszeit`, `Temperatur(°C)`, `Luftfeuchtigkeit(%)`, including UTF-16 BOM exports. It does not infer a timezone from naive logger timestamps.

```powershell
py -3 tools/normalize_vendor_csv.py INPUT.csv OUTPUT.csv --timezone Europe/Berlin --kind live
```

An explicit fixed offset such as `+01:00` is also supported, but use it only if appropriate for the whole recording period. IANA zones require available timezone data. Ambiguous autumn DST times and nonexistent spring DST times are rejected rather than silently shifted. Output is atomic and refuses overwrite. Inspect errors and preserve the original file; never alter a timestamp just to bypass validation.

The [public V2 sample](https://github.com/coldhand7/freetecreader/blob/master/DataLogger-SW-data_original_sample.csv) was used only for offline demo integration. It is not a measurement from this project's hardware and does not prove revision compatibility.

## HTTP API

GET-only read interface at `http://127.0.0.1:8766`:

| Endpoint | Response / selection |
|---|---|
| `/api/status` | Device/acquisition status, `hardware_verified`, live/demo counts and `mode: "local-only"` |
| `/api/readings?kind=live&limit=500` | `{kind, readings:[{timestamp,temperature_c,humidity_pct,source,kind}]}`; newest first |
| `/api/stats?kind=live` | `{kind,count,temperature_c:{min,max,mean},humidity_pct:{min,max,mean}}` |
| `/api/export.csv?kind=live` | All selected-kind rows as CSV by default |

`kind` defaults to `live` and accepts only `live` or `demo`. Readings default to 500; explicit limits accept integers 1..10,000. CSV export optionally accepts the same bounded `limit`. Statistics aggregate **all** stored rows of the selected kind, not only the chart window; empty metrics are `null` with count zero. There is no HTTP ingestion or device-control endpoint.

Device label/model knowledge is distinct from verified acquisition. `identity: "unknown"`, `connected: false` and `hardware_verified: false` do not mean Windows failed to enumerate a USB device; they mean this application has no verified active sensor transport.

## Dashboard behavior

The dashboard requests only live readings. Latest stored temperature/humidity, paired charts of the latest 50 rows, recent 10-row table, all-live min/mean/max and CSV export are available. It refreshes every 30 seconds while visible, uses a 10-second request timeout, and flags readings older than five minutes. A retained snapshot after a failed refresh is not fresh live data. There is no data generation, import UI, Wi-Fi credentials form or demo mode in the dashboard.

## Troubleshooting

- **No readings:** expected on first launch or with only demo imports. Import a valid real measurement export; do not mark demo data live.
- **Port occupied:** choose another free loopback port using `--port`; do not terminate someone else's service.
- **Phone cannot connect:** expected; loopback is PC-local. No LAN service has been configured.
- **Blank logger LCD:** not sufficient to diagnose a fault. Do not reset or remove the battery to troubleshoot; see [hardware](hardware.md).
- **Import fails:** check encoding, headers, finite numbers, kind and explicit UTC timestamps. Vendor files require normalization first.
- **Release checker fails/no release:** metadata availability is separate from application operation. It is not an installer or a firmware recovery tool.

For preservation and restoration use [security and recovery](security-recovery.md).


## Explicit original-FreeTec USB probes

These Windows-only commands open the physically correlated original `1941:8021:0100` HID device, unlike the read-only web server. Read [the protocol audit and excluded operations](usb-read-protocol.md) first. Close any other logger software. They do not reset, set the clock, change logging configuration or flash firmware.

```powershell
New-Item -ItemType Directory -Force ops | Out-Null
py -3 -m filament_monitor.usb_probe --confirm-read-config --output ops/config-check.bin
py -3 -m filament_monitor.usb_probe --confirm-read-config --latest-page --output ops/selected-page.bin
```

Choose a new filename each time: captures refuse overwrite and stay under ignored `ops/`. The default capture is configuration-only (32 bytes). Selected-page mode captures 352 bytes including private configuration and one data page, not the complete history or firmware. Console output contains only length and checksum, never the name/serial fields.

A failure aborts without fallback or immediate retry; inspect the cause rather than changing drivers. A successful read does not prove sample freshness or original timestamps. Do not feed a raw capture directly to CSV import, assign host acquisition time as its sample time, or label unknown-age data as a current reading.
