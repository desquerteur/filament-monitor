# Verification record

Checked on 9 December 2026 on Windows 11 with Python 3.13.17, PowerShell 7 and Node.js. These checks validate the local software foundation, not device acquisition, firmware, radio hardware or phone connectivity.

## Repeatable checks

From the repository root:

```powershell
py -3 -m unittest discover -s tests -v
pwsh -NoProfile -File tests/test_windows_tools.ps1
node --check web/app.js
git diff --check
```

- **21 Python tests passed:** validation and persistence; UTC timestamps; kind separation; atomic import rejection and row limits; formula-source rejection; CLI import/export/no-overwrite; read-only API; loopback/Host checks; traversal; full CSV export beyond 500 records; label versus acquisition status; vendor normalization, encoding and DST cases.
- **Six mocked release-check scenarios passed**, including accepted metadata remaining non-installing and rejection of wrong repository, draft, prerelease, missing tag and failed API access. All Windows tool scripts parsed successfully. Tests perform no device or network operations.
- **Actual Windows launcher smoke test passed:** started a separate loopback server on test port 18768 with an isolated temporary database, queried its status, then stopped its own process tree and removed the temporary database.
- **Read-only PnP inventory:** 1941:8021 present with healthy HID interfaces; candidate 10c4:8468 absent. This does not prove which USB device corresponds to the photograph.

## Vendor-format integration

The [public vendor-format example](https://github.com/coldhand7/freetecreader/blob/master/DataLogger-SW-data_original_sample.csv) was downloaded to a temporary directory, converted as **demo**, imported into isolated SQLite, and exported again: **491 records**, all still demo.

For this format-only test, `+00:00` was deliberately supplied; it was not inferred to be the original recording timezone. Original and normalized fixtures and the test database were removed. The public example is not a measurement of this filament box and is not included in the repository.

## Browser verification

Independent headless Playwright checks used the actual local backend and isolated fixtures:

- Widths **320, 375, 768 and 1280 px**: no page overflow; stacked mobile channels; readable chart labels.
- Empty state, a three-live/one-demo fixture, correct latest values and statistics, charts/table, explicit stale warning and demo exclusion.
- Malicious source text remained text; no script execution.
- API failure retained the prior snapshot with an explicit failure warning.
- No JavaScript errors observed. Test servers, browser contexts and temporary fixture files were closed/removed; an unrelated service on port 8765 was left untouched.

Actual empty-state screenshots: [desktop](assets/dashboard-desktop.png), [mobile](assets/dashboard-mobile.png). No synthetic measurement values are depicted.

## Original foundation boundary

The initial foundation checks above opened no USB transport and attempted no device command/reset/driver replacement. No firmware was read or written. No live measurements, Wi-Fi provisioning, installable GitHub release or phone-to-PC connection has been demonstrated. See [hardware evidence](hardware.md) and [security/recovery](security-recovery.md).


## Later USB-read validation (same day)

The device was physically correlated by USB-only unplug/replug. An independent original-vendor offline binary audit and pinned Android source audit agreed on the exact profile and bounded read framing. After source/code review, **56 Python tests passed**, including literal nonzero-address framing regressions, worker/profile/output/timeout checks and pure record decoding.

One actual 32-byte configuration read succeeded, followed by two successful 352-byte selected-page captures. The stored sequence preserved the preceding records and grew between captures, demonstrating ongoing logging without setting the clock, changing configuration, clearing data or reflashing. These were actual device bytes, not a simulator. Original measurement timestamps were unavailable and were not replaced with host capture times or imported into the live CSV dataset.

Private capture bytes and personal measurement values are deliberately absent from this repository. Only the implementation, synthetic tests and verification outcome are published. The initial no-USB result above is historical, not the current acquisition capability. See [protocol details](usb-read-protocol.md).

## Combined deployment and mobile check (same day)

The completed integration passed **67 Python tests** and the Windows parser/release-check suite. Real offline capture import kept USB records separate from zero live/demo CSV rows; original sample times stayed null. Actual native one-shot/watch collection, repeated host observations and persistent sanitized JSONL export were checked. The combined launcher and ownership-checked stop helper were exercised, including port release and restart without deleting data.

The dashboard was read on an authorized Galaxy S20 FE over a temporary USB/PC loopback bridge. It displayed actual captured statistics, unknown sample recorded time and an empty separate CSV archive. The phone disconnected before additional physical portrait/refresh checks; physical-phone verification is **landscape only**. Headless checks at 320/375/768/1280 px covered narrow layouts, errors/recovery, keyboard operation and reflow. No physical portrait or wireless pass is claimed.

ADB mappings were gone after disconnect. Chrome first-run setup was completed signed out using installed Chrome and Google defaults; no account or extra browser was installed. No orientation write ran; no network/admin/accessibility setting changed. Published screenshots use empty isolated databases; actual personal measurements were not copied into Git.


## Exact-value observation graph follow-up

80 Python tests passed, including adjacent-native-capture observation fixtures and nine TLS bridge tests. Isolated Chromium checks covered exact values/capture bounds, coincident X selection, hover, keyboard/mobile tap, 320/375/768/1280 px layouts, stale/error recovery, empty-state behavior and USB/CSV separation. A live read-only Chromium check of the running localhost dashboard rendered two graphs and 107 confirmed additions with explicit unknown original times, without JavaScript errors. Private measurement values were not copied into Git.

The combined monitor was safely restarted against its existing database to load the new endpoint; history was preserved and collection resumed without device-setting writes. The independent private-IP TLS proxy was started, but the phone disconnected before physical wireless verification. No phone Wi-Fi success or native radio capability is claimed. Native full-memory oldest-record overwrite remains unverified; selected-page rollover and application retention are separate facts.

## Desktop 1.0.0

Playwright checked all five range controls on a private archive copy and a
synthetic boundary fixture at 320, 390, 781 and 1160 px. The 6h and 24h
windows can contain identical observations but now retain different time
axes. Run `node tests/web_history.cjs` with Playwright Chromium installed.
The test never starts a hardware collector. It covers cancellation, busy
retry, successful repeated clear, CSV isolation, reset hold and batch display.

An isolated copy of a previous native page baseline was compared against
the connected physical logger on the following page. A bounded USB read
recovered a completed page plus the current partial page without writing
to the production archive. This is a retrieval check, **not** proof of
battery logging or full-memory overwrite. See [usage](usage.md) for the
separate physical test and [installer checks](installer.md) for packaging.

The 1.0.0 Windows build passed 95 Python tests and six Windows helper checks.
The installed Python runtime loaded the packaged dashboard with a temporary
archive and no running collector. Both the archive and synthetic Playwright
runs passed again with that runtime. The installed worker also retrieved real
data across a page transition into a temporary database. The production reset
hold rejected the old page as intended. A second shortcut reused the original
window, and closing it released port 8766. No sensor data is bundled.

## Desktop 1.0.1 — offline time estimates

A real USB removal and return about 114 minutes apart were matched to the
surrounding native reads by checking Windows device events, capture digests
and adjacent records. The next read included 116 new contiguous one-minute
slots across three pages. The extra slots are consistent with time between
the USB reads and the unplug/replug events. The old chart gave all 116 a
single x-coordinate. Replaying a private copy now yields 116 distinct estimates
at one-minute spacing, 114 inside the disconnect. The first and last estimates
inside the gap were about 32 and 29 seconds from its edges. This checks cadence
and wall-clock alignment, not an independent reference clock in the sensor.

99 Python tests and six Windows helper checks passed. Browser checks on a
fixture and the real archive covered all five ranges at four widths, estimate
labels, separate PC times and cursor movement. The fixture also advances the
browser clock to verify that a rolling window cuts through a batch rather than
dropping it all at once. The test server runs without a USB collector.

## Desktop 1.0.2 — Temperatursensor

The standalone upgrade from 1.0.1 kept the SQLite archive byte-identical.
The Windows desktop and Start links opened the same window. Taskbar name
and icon, settings registration, setup icon and dashboard were checked
on Windows 11. The USB logger was disconnected during these UI checks.
The bundled runtime passed the archive and fixture browser runs at 320,
390, 781 and 1160 px. The isolated installer test also exercises legacy
shortcut migration, reinstall, uninstall and unrelated-file retention.

## Desktop 1.0.3 — German dashboard and USB retry

- 102 unit tests, six Windows tool checks, isolated setup and the installed
  runtime browser tests passed. The 1.0.2 upgrade preserved the SQLite file
  byte for byte. A peak above the default humidity range expanded the
  right axis without clipping the measurement.
- Run `node tests/web_history.cjs --day` for a synthetic 24-hour reconnect
  from page 67 to 90. Both 320 and 1160 px views show 1,440 selectable
  records, with the first and last near opposite plot edges. A repeated
  snapshot added no duplicates in the storage test.
- With USB disconnected, one click in the installed app returned HTTP 202
  and spawned one fresh USB worker. Repeated disconnect, return and queued
  retry were exercised offline. These checks do not prove a day on battery
  or a physical reconnect with this build.

## Desktop 1.0.4 — bilingual calendar ranges

From the repository root, create a fresh ignored directory, then run:

```powershell
New-Item -ItemType Directory -Force ops/ranges
py -m tests.year_archive ops/ranges/year.sqlite3
node tests/web_year.cjs ops/ranges/year.sqlite3
```

The benchmark refuses an existing file. Reserve at least 3 GB. It simulates 525,600 minute readings with overlapping full-page snapshots and periodic new baselines, not a physical logger wrap. On the test PC, source SQLite was 2,063,990,784 bytes, indexed SQLite 2,091,573,248 bytes. First indexing took 27.4 s. The year query took 1.30 s, returned 1,920 plotted records and preserved isolated peaks of 37.5 °C and 85% RH. This excludes separate raw capture files and filesystem allocation overhead. At one single-page read per minute, 525,600 × 352 bytes is about 185 MB of raw payload per year; actual disk usage may be considerably larger.

The browser checked 60 / 360 / 1,440 / 10,080 / 43,200 / 525,600 records for the six periods ending 15 December 2026 at 15:00 UTC, language switching, decimal formats, reload persistence, range reset and layout from 320 to 1,160 px. Calendar months vary in length.

## Windows app update checks (1.0.11)

Use isolated installations, synthetic readings and controlled release metadata.
Keep the [signed installer checks](#windows-app-update-checks-106) below. For
each upgrade, compare the archive before and after without a live collector.

- Test both transitions: an older automatic updater installing on normal
  exit, and a click-only build installing a newer signed build.
- Record requests at launch and after a simulated day. Only release metadata
  should be requested. Confirm that closing with an available version does
  not start Setup. Repeat with `updates.disabled`: expect no background check.
- In both languages, open Settings with the gear and return to the chart.
  Check the available-version notice. Test the button with notifications
  off, no newer release, offline, and a rejected signature.
- With a newer version available, click once. Keep a simulated read and
  archive write pending; verify that handoff waits for completion. Check
  that the app reopens at the target version, reports success once and
  does not repeat the notice on the next launch.
- Reject update requests from the bridge or with an invalid Host, Origin,
  token or action. A rejected request must not launch Setup.

## Windows app update checks (1.0.6)

The 1.0.6 unit suite covered numeric version comparison, stable-only selection, strict
repository paths, duplicate and oversized assets, untrusted redirects, failed
verification, cancellation and close-only handoff. The local HTTP tests rejected
bridge, wrong-origin and invalid-token setting changes.

For release validation, run the signed build described in [installer.md](installer.md).
Call the generated Update.exe with exactly two arguments (target version and a
directory containing the setup and its .sig) for verification only. Expect exit
code 0. In a separate scratch directory, change a byte of the signature, then
restore it and change the installer. Both must fail. Never sign a test payload
with the release key.

The 1.0.6 Windows check accepted a valid installer and rejected both modified
copies. A harness using the older version number and local release metadata
staged the signed upgrade, waited for process exit and updated the 1.0.5
installation. The archive hash stayed unchanged. Browser checks exercised
both languages, the off switch across reload and a fresh check when re-enabled.

## Windows startup regression checks (1.0.7)

Reproduced a silent duplicate launch against a real named event with no window
using the 1.0.5 code. Separately reproduced a bound but non-listening loopback
socket and captured a stack in HTTPServer.server_bind → socket.getfqdn.
The fixed path uses TCPServer.server_bind directly and sets server metadata
from the actual address. An offline test rejects any reverse lookup.

The Windows tests cover a missing owner window, delayed readiness, denied
focus, an off-screen minimized window, browser handoff, and a simulated time
jump during startup. The launcher was also exercised on an isolated Windows
desktop with a missing runtime, blocked setup and update gates, and a live
event with no window. No forced restart, sleep or hibernation is part of the
test suite. Physical sleep and Fast Startup are not implied by these tests.

On Windows, the same installed process and browser window survived two
Modern Standby cycles. After resume, starting each of the desktop, Start and
taskbar links restored the minimized window and foreground ownership was
confirmed against its original window handle. The archive hash was unchanged.
This was not a Fast Startup shutdown or a forced hibernation test.

## Local server recovery (1.0.11)

- In a 1.0.9 window-loop simulation, one missed window enumeration returned
  from the loop despite a still-running browser. The regression test now covers
  a single miss, a long clock jump, a refused update close and reattachment.
- In an isolated Windows desktop with a separate port, event names, profile
  and no USB worker, terminating the embedded Python backend produced a
  new server session with the same marked browser HWND. Closing that window
  stopped both backend and supervisor. This is a fault-injection test; it
  does not establish the cause of an outage on another machine.
- Run **node tests/web_history.cjs --recovery** to stop and restart a temporary
  HTTP listener and exercise cached chart access and reconnection.
- Run **node tests/web_history.cjs --updates** for the click-only controls and
  one-time installed notice. Release checks must additionally use real signed
  builds on Windows.

## CSV and chart checks (1.0.12)

- The HTTP tests previewed and saved synthetic UTF-16 FreeTec, normalized
  and USB files, checked German and standard round trips, rejected a changed
  preview and kept USB data separate.
- A generated year of 525,600 one-minute readings imported from USB CSV.
  A second preview counted 525,600 duplicates and zero additions. The plot
  returned 960 points for this constant-value case; statistics used every row.
- German Excel 16.0 opened Windows exports using the local list and decimal
  separators. The USB sheet had six columns and the archive had five.
  Decimal measurements, including a negative temperature, were numeric cells.
