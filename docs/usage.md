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

Legacy command-line imports are limited to 20 MiB and 100,000 rows. Validation failure rolls back the complete import. **Reimport is not idempotent:** duplicate rows are retained and change counts/averages. Keep an import log or use a fresh database for repeated experiments.

## Import CSV in the Windows app

1. Select **Import CSV** beside the chart source. Choose the file. The app
   previews the format, time span, rows, duplicates and new readings locally.
   No file name is sent to the server and preview does not save readings.
2. For a FreeTec table, verify that the recording clock used the PC’s local
   time. If not, specify the correct fixed offset for the file. Ambiguous
   or nonexistent local times need attention before saving.
3. Confirm the import. The chart switches to the CSV archive or demo dataset,
   including older files outside the current USB period. Choose the source
   above the plot to return to USB. USB offsets and PC USB history deletion
   never change imported rows.

The Windows file picker accepts up to 128 MiB and 600,000 measurements per file. Split larger archives with the same header on each part. Supported formats:

- Native USB exports, with either standard or German Excel separators.
  A non-empty estimated time is plotted as the CSV timestamp, otherwise
  the first observation is used. Neither is asserted to be a sensor clock
  reading. The source label retains the time basis and address.
- FreeTec table exports, including UTF-16 with BOM and tab separators.
- Normalized files below. A missing kind defaults to live. Do not mix live
  and demo in a single file.

Import validates the complete file before committing. Repeated rows with the
same UTC time, values, source and kind are skipped, within and across files.
Different USB addresses remain distinct. A changed file or a changed set
of missing rows needs a fresh preview. The CLI has separate legacy semantics.

**Export:** select **CSV** for UTF-8, commas and decimal points. **Excel (DE)**
uses a UTF-8 BOM, semicolons and decimal commas. Both use UTC timestamps.
USB export includes every reading in the selected time window. CSV archive
export includes the entire chosen archive. Exporting and reimporting USB data
creates a separate CSV copy, not a second USB acquisition.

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

`kind` defaults to `live` and accepts only `live` or `demo`. Readings default to 500; explicit limits accept integers 1..10,000. CSV export optionally accepts the same bounded `limit`. Statistics aggregate **all** stored rows of the selected kind, not only the chart window; empty metrics are `null` with count zero. No endpoint writes to the device. The installed desktop alone accepts authenticated local CSV uploads at POST `/api/csv/preview` and `/api/csv/import`. Send the same bytes and session token twice; confirmation also requires the preview digest. GET `/api/csv-window?kind=live` plots the full archive or the requested inclusive `start` and `end` in UTC milliseconds. Append `&excel=de` to either CSV download URL for German Excel.

Device label/model knowledge is distinct from verified acquisition. `identity: "unknown"`, `connected: false` and `hardware_verified: false` do not mean Windows failed to enumerate a USB device; they mean this application has no verified active sensor transport.

## Dashboard behavior

The separate CSV archive panel requests only live readings; the dedicated USB panel uses its own snapshot endpoint. Latest stored temperature/humidity, paired charts of the latest 50 rows, recent 10-row table, all-live min/mean/max and CSV export are available. It refreshes every 15 seconds while visible and expanded, uses a 10-second request timeout, and flags readings older than five minutes. A retained snapshot after a failed refresh is not fresh live data. The main chart can also show demo or imported readings without combining them with USB records.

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

## Actual USB collector and separate snapshot archive

`capture-usb` explicitly opens the matched original FreeTec through the bounded read path. It reads a configuration/anchor/selected-page bundle; it does not change logging settings.

```powershell
py -3 -m filament_monitor capture-usb
py -3 -m filament_monitor capture-usb --watch --interval 60
py -3 -m filament_monitor export-usb-snapshots C:\path\usb-history.jsonl
py -3 -m filament_monitor import-usb-snapshot C:\path\saved.bin --observed-at 2026-12-09T14:00:00Z
```

The last timestamp is a **synthetic command example**, not a measurement. Offline import requires the actual host capture time and never opens USB; its provenance remains operator-imported rather than a newly verified transport read.

Watch mode stays foreground until Ctrl+C. Its interval is an integer 60–86,400 seconds, after each completed attempt; `--interval` requires `--watch`. Failed attempts use safe messages and wait until the next interval—no immediate retry, reset or driver fallback. Successful raw transport captures remain in ignored `ops/captures/`, including diagnostic bytes if decoding fails. Invalid bytes do not replace the last valid snapshot.

The dedicated `usb_snapshots` table preserves sanitized capture history outside the live/demo CSV table. It stores host observation time and an allowlisted record set, not raw configuration/name/serial. Each record has `recorded_at: null`. Current-page count/min/mean/max cover that capture alone; repeated polls are not combined into a fictitious larger sample population.

JSONL exports one sanitized API-style envelope per capture, oldest host observation first, and refuses an existing destination. No raw fields or firmware bytes are exported. Preserve SQLite separately as described in [recovery](security-recovery.md). Raw-capture retention is manual; nothing silently erases captures.

### Snapshot HTTP endpoint

`GET /api/usb-snapshot` is read-only and accepts no query parameters. Its envelope contains:

- `source: "FreeTec USB stored records"`, `latestpage_only: true` (false when `snapshot.catchup_records` contains earlier-page additions), `recorded_at_known: false`, `timestamp_basis: "host_capture_time_only"`.
- `snapshot: null` when absent; otherwise host `observed_at`, hash, provenance, transport-verification-at-capture flag, selected page, configured interval, whether records changed, sanitized records and metrics.
- Records: `address`, `temperature_c`, `humidity_rh` (0–100 **percent RH**), `interval_seconds`, `recorded_at: null`.
- Metrics: `count` and per-channel `min/max/average`, over only that selected page.

A prior successful capture does not prove that USB remains connected. The UI distinguishes USB-read time, unknown sample times, stale saved data and API failure. Address order does not establish current-session chronology. USB data is excluded from `/api/readings`, `/api/export.csv` and live/demo statistics. Use the separate USB CSV link instead.

### Combined Windows helper

`Start-Monitor.ps1 -CollectUsb [-IntervalSeconds 60]` requires PowerShell 7 and starts one opt-in collector with the read-only server. The default helper does not open USB. Foreground Ctrl+C cleans up its own collector tree. `Stop-Monitor.ps1` handles only the tracked background instance, validating PID start time and project command; it never terminates an arbitrary port owner or deletes measurements.

### Phone bridge boundary

The real Android test used a temporary ADB USB reverse mapping from phone port 8766 to this PC's loopback port 8766. It disappeared on disconnect; no forwards remained. No sensor radio, LAN service, router exposure or Tailscale configuration was used. This proves a wired phone/PC bridge, not wireless standalone access.


## Interactive USB observation graphs

The dashboard defaults to German. Open the **Settings** tab with the gear at the top right and select **English** or **Deutsch**. Choose **Back to chart** / **Zurück zum Diagramm** to return. The choice is saved in this browser profile for this local address. Changing languages keeps the current range; a normal launch starts on **24 h**. Windows setup stays German and pre-browser startup errors are bilingual.

The six periods are **1 h**, **6 h**, **24 h**, **7 days**, **1 month**, **1 year**. They run to now, not to the last sample. A week is 168 hours; month and year subtract calendar months in local time, clamping to the last valid day. Every period reads the full matching PC archive, not just the recent list. Empty portions stay empty. Time details separates the selected estimate from the PC read. These ranges do not delete older records. **Recent / Verlauf** below the plot retains its separate cap of 2,000 additions from the latest 2,049 captures. **USB page / USB-Seite** shows the last page in address order without sample times.

**Est. / Geschätzt** indicates an interval-based estimate. **PC** indicates first observation, not measurement. Inspect paired readings by hover, touch or keyboard. Displayed times are local, API timestamps UTC. Simultaneous records break lines. A gap breaks a line above three minutes or 1.5 times the recorded USB interval, whichever is longer. Imported CSV uses three minutes. Statistics use all confirmed additions in the period. When there are more than 2,000, each of 480 time buckets contributes the first, last and both channels' minimum and maximum records, with duplicates removed. The selector inspects those actual paired records rather than interpolated samples. The CSV archive is separate.

**Archive indexing.** On upgrade SQLite derives an indexed table from stored USB snapshots without rewriting those snapshots. New captures update it in the same transaction. Clearing local USB history clears the index too. The read-only GET endpoint `/api/usb-window?start=...&end=...` takes inclusive Unix milliseconds spanning up to 367 days. The counts, means, estimates and gaps cover the entire window; up to 2,880 paired points include break flags. The older observations endpoint still serves Recent.

**How often to reconnect.** The current reader can address 255 pages × 64 four-byte slots = 16,320 positions, an upper bound of 11 days 8 hours at one minute per record from empty. This is a calculation, not verified usable capacity. Reconnect at least weekly and more often near the final page. Reading does not free slots. Do not rely on recovering a wrap, detecting an entire missed cycle, or indefinite unattended logging. Month and year views depend on the PC archive.

**PC USB reads.** In desktop Settings, choose Every minute (default) or Every 5 minutes. This PC remembers the preference across restarts. After a successful read the timer runs from completion, even if you change the setting mid-wait. Reconnect detection and Read now still work immediately. The logger keeps recording at its own rate on battery or USB. Five one-minute records are still five records. The last known logger interval comes from a verified capture. On the original 16,320-record model a short SET press displays the interval; the [manufacturer manual, pages 13 and 23](https://www.pearl.de/pdocs/NC7004_11_93776.pdf#page=23) describes a separate 1–240 minute setting in the vendor software. Temperatursensor never writes that setting.

**Zoom and export.** As of 1.0.9, scroll up over the chart to zoom around the nearest reading, or down to return one step. Browser zoom gestures remain available. The chart shows its local start and end above the plot, a time at the cursor and a picker for individual readings. The USB details show the theoretical recording duration from empty at the last verified interval. No control writes to the logger.

Focus the chart and use the **+** key to halve the period around it down to 15 minutes. Each zoom loads a fresh selection, including previously hidden points. The **−** key steps back; **0** or selecting the active period again resets zoom. Local clock labels use round steps, widening as space requires. **Time details** expands the USB observation history for the selected point. On the local dashboard, **CSV** downloads the entire selected period, not the reduced preview. GET `/api/usb.csv?start=…&end=…` uses the same inclusive Unix millisecond bounds as the chart, up to 367 days. UTC estimates (blank when unavailable), first PC observation, address, raw °C, raw % RH and interval in seconds have separate columns. An import retains the distinction between estimated and first-observed times in the source field. Recent and page views do not define a period.

**Display offsets** add up to ±10 °C and ±20 percentage points in 0.1 steps to the USB chart and statistics only. They are simple shifts, not sensor calibration; results are not clipped to physical limits. Reset to zero to compare with the raw page. Dark mode and offsets are stored in the browser profile, not in the archive or device.

The left temperature axis adapts to visible values. Relative humidity starts at 10–50% and expands outward as needed. This is not a sensor setting. The [manufacturer manual, page 39](https://microsites.pearl.de/storage/rel/52/237919.pdf) specifies 10–99% RH. The USB chart flags values at or near the lower limit (11% or less) as indicative.

The desktop polls for a matching Windows HID path about every three seconds while idle. Changes wake the collector. Only a fresh, profile-verified worker may read data. Normal reads resume a minute after success; a present but busy logger is retried after ten seconds. **Erneut versuchen** or **Jetzt auslesen** requests an immediate read through a same-origin, session-token protected POST to `/api/retry-usb`. Multiple pending requests coalesce. A read already underway must finish first. A browser without desktop controls can only refresh saved data; the WLAN bridge cannot request a read.

The desktop shortcut launches a dedicated app window using the installed browser. The desktop server adds a collection field to /api/status (checking, waiting or captured); the plain server returns null. This reports capture attempts, not continuous connectivity. The legacy device fields remain unverified. The desktop and CLI share a Windows collector lease. If the port or collector is busy, close the previous monitor before opening another.

`GET /api/usb-observations?limit=500` derives additions from adjacent native captures with a matching prefix, validated forward catch-ups and the first additions after clearing. It excludes operator imports, initial-page baselines and uncertain page transitions. The displayed previous/first capture window describes PC observations, **not a proven sensor sampling interval**. The first-observed time is the completing capture's PC time; it is never written to the logger. Keep the collector running and the PC clock accurate for a useful future observation timeline. Disconnects, clock jumps, page transitions or missed captures can leave gaps. This is deliberately incomplete rather than fabricated history.

### Timing after a disconnect

For two or more consecutive new slots, the app checks that their addresses follow the previous native record, that their intervals match the previous slot and current configuration, and whether both USB reads fit uninterrupted logging. It uses the interval **stored by the logger**, not the polling period. When both reads fit, the first new sample falls within one interval of the earlier read and the last within one interval of the later read. The chart takes the midpoint of the possible positions and spaces the samples by that interval. See the [exact calculation and limits](usb-read-protocol.md#interval-based-time-estimates).

**Slightly late reconnect (source build).** A delay of one minute after nine days of one-minute samples used to put all 12,960 points at the read time. For a continuous batch covering at least a day, if the second read misses the timing window by at most 60 seconds on the late side, the chart now estimates from the earlier read alone. The first point is half a logging interval after that read. These times are still **estimates**: a pause and a delayed read can look alike. Larger mismatches remain on PC time. The chart index rebuilds once when opening an older archive; no original capture is edited.

The API adds `estimated_at` (UTC) and `estimate_basis: "device_interval"` only where supported. `first_observed_at` and `timestamp_basis` still describe the PC read. `recorded_at` remains null. Estimates are calculated on demand, so existing captures benefit without reimport, migration, clock synchronization or a logger reset. The raw page and JSONL export remain unchanged. Single additions, ambiguous changes, missing anchors after a clear and implausible gaps get no estimate. An absent estimate does not mean the sample was taken at reconnect.

## Retention: device versus application

- **Logger memory:** storage-page rollover was observed while logging continued. This does not prove oldest-record overwrite at full capacity on this exact revision. That behavior remains unverified; no full-memory experiment, erase or clock/configuration write was performed for the demonstration. Do not rely on the PC application to change the logger's retention policy.
- **PC history:** accepted captures remain in SQLite and JSONL export; collection has no automatic age/count deletion. Overlapping snapshots are preserved, not pooled as independent samples. Application history is distinct from device memory and is limited by PC disk space. Back up the database/exports; a graph's bounded query limit does not delete older captures.

## Optional private Wi-Fi bridge

The wired localhost dashboard remains the primary handoff. A separate opt-in TLS bridge can expose only allowlisted read-only routes on one existing private IPv4 interface. This is **PC Wi-Fi**, not a radio or firmware feature of the FreeTec. PC, USB connection and collector must remain running; phone and PC must share a reachable private network.

For the prepared local pairing:

```powershell
pwsh -NoProfile -File tools/windows/Start-WifiBridge.ps1
pwsh -NoProfile -File tools/windows/Stop-WifiBridge.ps1
```

The helper requires a locally prepared TLS certificate matching the PC address, private key and current-user DPAPI-protected password under ignored `ops/lan/`. It does not silently generate an unauthenticated service, change network category, open firewall/router ports, configure Tailscale or install a CA. Certificate expiry/address changes require renewed pairing. Credentials are in the secrets catalog, never in the repository or URL. With the prepared interface the URL is printed by the helper. A self-signed certificate requires deliberate fingerprint verification before trusting it; do not disable certificate checks globally. An unreachable phone may require a narrowly scoped Private-profile firewall exception; this has not been added automatically. Physical phone-over-Wi-Fi validation is pending phone reconnection. Stop only the bridge to retain the wired monitor.


## Settings and app updates

Open the gear at the top right to switch from the chart to **Settings** / **Einstellungen**. Here you can adjust appearance and display offsets, read the manual logger reset instructions or manage PC history. Offsets change the display, not the archive or USB CSV export.

In the installed Windows app, look under updates for the installed version. Select **Check & install** / **Suchen und installieren** to check and install in one step. If the app already shows an available version, use **Update now** / **Jetzt updaten** instead. Either button authorizes installation if a newer stable version is available. You do not need to close the window yourself.

Turn off **Update notifications** / **Update-Hinweise** to stop background checks. You can still update with the button. See [app updates](installer.md#app-updates) for older versions, verification and recovery.

**Diagnostics.** In Settings, select **Open in Notepad** under **Diagnostics log**. The offline message and Settings both provide **Copy log path**. Paste the path into **Win + R** and press **Enter**. [Reading the log](diagnostics.md)

## Clearing history and battery logging

**PC only.** In the installed desktop app, open **Settings** and choose **USB-Verlauf auf dem PC löschen …**.
Cancel leaves data untouched. **PC-Verlauf löschen** permanently removes all
USB snapshots (including file imports) and their derived observations from
this database, not just the visible range. The poller and clear operation
share a lock: a busy read can require a retry. The app remembers the last
native page and slot to exclude the already-seen prefix on subsequent reads.
Newly discovered records may predate the click if the device was offline.
There is no automatic raw-file reimport. Manually importing an old file or
restoring an old database can restore old data. CSV datasets, exports, raw
captures, backups and the physical device are untouched.

**Device only.** Back up wanted data first. For the verified original black
FreeTec, disconnect USB, remove the battery and reinsert it while holding
**SET**. This destroys stored device readings, including anything not yet
copied. See the [manufacturer FAQ dated 2 March 2010](https://www.free-tec.de/USB-Temperatur-REF-70043-919.shtml).
There is no USB erase operation in this app. If a hardware-reset hold is
active, replug after the reset. A native, non-full mirrored page pointer
below the old page, with a continuous read from page one, releases the hold.
A file import, normal rollover with a full indicator or old page cannot
release it. The hold is a recovery safeguard, not part of ordinary PC clear.

**Battery check.** With a working battery installed, disconnect the logger
for several logging intervals. Reconnect and open the monitor. Compare the
new stored slots against the last USB read before disconnection. For a fresh
reset, check that more records exist than could have accrued since reconnect.
The PC is not collecting while disconnected. A forward jump fetches the
previous page through the current one and removes overlapping records.
A newly installed database with no previous cursor starts at the active
page. A decreasing pointer is not proof of wrap; the app does not traverse
unconfirmed older pages. A catch-up may take up to 124 seconds. The earlier
pages from that read are shown separately; they remain in the JSONL export
after the next poll. All additions from a batch share the same first-seen
time, even when the chart can estimate their individual times. The current
unit’s full-memory overwrite setting is unverified. Do not rely on unlimited retention.
