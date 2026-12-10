# Filament Monitor visual system

## Intent
A local workshop instrument for inspecting stored filament-box measurements. Put saved USB captures first, with scope, read time, and unknown sample age foremost. Timestamped CSV readings remain a separate archive with their own charts and export. Neither surface claims an active sensor or generates readings.

One instrument surface per dataset. Use borders and spacing to separate sections, not a grid of ornamental cards. No gradients, illustrations, remote images or animations.

## Tokens
- Paper: `#f5f7fa` — application background and the USB metric groups.
- Panel: `#ffffff` — instrument surface.
- Ink: `#17324d` — primary text, controls, live temperature trace.
- Plot: `#edf3f8` — graph background.
- Blue: `#1765a6` — live humidity trace and keyboard focus.
- USB ink: `#155450` — USB section rule, dataset label, disclosure, and USB temperature marks. Wash: `#e8f4f1` — USB header, table headings, and record inspector.
- Warning ink: `#765000`; warning wash: `#fff2cd`. The USB error state also uses explicit text, not color alone.
- Secondary text: `#526477`; borders: `#c6d3df`.

## Type and layout
Use local `Segoe UI`, `Helvetica Neue`, Arial, sans-serif. Body: 16px with 1.5 line height. Page heading: 28–40px, medium weight. USB heading: 24px, above 16px status and 13px metadata labels. Record values and statistics use tabular numerals. Labels use sentence case except the uppercase dataset marker.

Maximum content width 1120px, centered. Spacing: 4, 8, 12, 16, 20, 24 and 32px. Panel radius 14px; controls and inset metric groups 6px. USB metadata is three columns and metric groups are two; both become single columns at 680px and below. The USB table wraps its headers within the content width. The live ledger has its own horizontal scroll region if necessary. Interactive targets are at least 44px tall.

```text
Filament Monitor                                        Refresh readings
+ USB stored readings · Saved USB capture, not live --------------------+
| Capture state / source / USB read at / unknown sample recorded time   |
| Selected page and sample count / comparison / provenance             |
| Temperature min / mean / max     | Humidity min / mean / max          |
| Stored sample details (disclosure opens address-ordered table)       |
| New records first seen by the PC: temperature and humidity charts   |
| Shared record selector, exact values and host observation window    |
+-----------------------------------------------------------------------+
Live CSV archive — separate timestamped dataset
Latest timestamped reading / temperature and humidity history
Recent readings ledger                                   Export live CSV
```

## Behavior and accessibility
- USB and CSV fetch independently. A USB request failure retains the last loaded capture and marks it as potentially stale. Loading, no saved capture, empty selected page and loaded page are distinct. Refresh reads local APIs, not hardware.
- Host USB read time is not measurement time. Individual recorded times and age stay unknown. USB statistics and sample details cover only the selected storage page; numeric address order is not a timeline. Unchanged captures are not described as new measurements.
- The USB observation graphs show up to 500 confirmed new records versus PC first-observation time in UTC, never original sample time. Unconnected points avoid implying readings between captures; different records can share an x-coordinate. Selected marks are larger and filled in both graphs. A shared, 44px-tall native selector gives keyboard and touch access to every record, including coincident points. The inline inspector shows exact values and the interval in which the addition was observed, not a measurement-time interval. Charts and detail grids stack at 680px and below.
- The observation fetch has its own empty, failure, and stale-data notices. Baseline records, changing selected pages and capture gaps can leave omissions; the timeline does not claim complete device history.
- The FreeTec NC7004-675 was tested through the read-only USB path; a local API response is not a hardware connection. Firmware and Wi-Fi remain unverified.
- CSV requests and export use `kind=live`. Archive charts show up to 50 returned samples; the recent table shows up to 10. Archive statistics describe the entire live dataset. USB records are excluded.
- Visible 3px keyboard focus, native buttons and disclosure, semantic table headers, polite status announcements and no motion. No external fonts or network assets. No material-specific humidity targets or inferred safety claims.
