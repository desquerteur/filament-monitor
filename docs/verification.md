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

## Not verified

No USB transport was opened, no device command/reset/driver replacement was attempted, and no firmware was read or written. No live measurements, Wi-Fi provisioning, installable GitHub release or phone-to-PC connection has been demonstrated. See [hardware evidence](hardware.md) and [security/recovery](security-recovery.md).
