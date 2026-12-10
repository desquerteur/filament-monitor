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
