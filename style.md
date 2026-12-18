# Temperatursensor visual system

## Intent
A local workshop instrument for inspecting stored filament-box measurements. Put saved USB captures first, with scope, read time, and unknown sample age foremost. Imported CSV readings use a separate archive. A source selector shows one dataset at a time in the main chart. Neither surface claims an active sensor or generates readings.

One instrument surface per dataset. Use borders and spacing to separate sections, not a grid of ornamental cards. No gradients, illustrations, remote images or animations.

## Identity
- Use the transparent local mark in `web/logo.svg` with the exact wordmark **Temperatursensor** in the existing heading face. Keep the device label separate.
- Use graphite #303b47 for the thermometer and its three outside scale marks. Carmine #dc1637 connects the fluid, bulb and upper-right signal motif. The glass and outer keyline are white #ffffff. Keep the background transparent. At 32 px and below reinforce both the outline and white keyline.
- Header: 60 px square with a 12 px gap. At 420 px and below, 40 px with an 8 px gap and 24 px heading. Use an empty image alt alongside the name.
- Export square 16/20/24/32/40/48/64/96/128/256 px frames with tools/windows/Build-Icon.cjs. Use the same ICO for browser, window, shortcuts, Settings and setup. See docs/installer.md for build verification.

## Tokens
- Paper: `#f5f7fa` — application background and the USB metric groups.
- Panel: `#ffffff` — instrument surface.
- Ink: `#17324d` — primary text, controls, live temperature trace.
- Plot: `#edf3f8` — graph background.
- Blue: `#1765a6` — live humidity trace and keyboard focus.
- USB ink: `#155450` — USB section rule, dataset label, disclosure, and successful read state. Wash: `#e8f4f1` — USB header, table headings, and record inspector.
- Warning ink: `#765000`; warning wash: `#fff2cd`. The USB error state also uses explicit text, not color alone.
- Secondary text: `#526477`; borders: `#c6d3df`.

## Type and layout
Use local `Segoe UI`, `Helvetica Neue`, Arial, sans-serif. Body: 16px with 1.5 line height. Page heading: 28–40px, medium weight. USB heading: 24px, above 16px status and 13px metadata labels. Record values and statistics use tabular numerals. Labels use sentence case except the uppercase dataset marker.

Maximum content width 1120px, centered. Spacing: 4, 8, 12, 16, 20, 24 and 32px. Panel radius 14px; controls and inset metric groups 6px. USB metadata is three columns and metric groups are two; both become single columns at 680px and below. The USB table wraps its headers within the content width. The live ledger has its own horizontal scroll region if necessary. Interactive targets are at least 44px tall.

## Desktop comparison surface
- Put FreeTec polling status and last PC read above a single white comparison chart. Use a 32px title, 13px context and a 14px range bar with a 3px active underline. Collapse capture details and CSV separately.
- Temperature: red #b63841, left axis. Humidity: blue #1369a8, right axis. Match each label and table row to the 2.3px trace. Thin #dbe3e9 grid, dashed #73899c cursor, white-edged paired markers. Selected values are 30px, 24px at narrow widths. Amber #855018 indicates waiting or unverified state.
- Plot height 36vh bounded to 240–440px. Stack controls at 780px; keep both axes and shift the selector below paired values. Use 44px-tall controls. No remote assets. Use the Windows Performance Monitor icon on local shortcuts.
- Use local time on the chart. Prefix selector entries with “Geschätzt” for interval-derived times or “PC” for first observation. Explain the prefixes in the footer. Show the selected estimate and device interval when available, local PC read time and local capture bounds below in wrapping 12px text. Do not rely on color to distinguish estimates. Separate gaps over three minutes and simultaneous records. The USB page uses storage addresses instead. The 1h, 6h and 24h axes span the full selected duration up to now, including empty stretches. Verlauf fits the latest available additions (up to 2,000). Show window bounds, sparse coverage and no-data guidance in text. Hover, touch, arrow keys, Home/End and the selector update both values together.
- Earlier-page batches have a separate disclosure and address table, never invented timestamps. The pending hardware reset notice uses the warning wash above the chart. The manual reset guide and outlined PC-only action sit below the chart, with 14px type, 12px gaps and underlined blue help links.
- Use a native modal for irreversible PC deletion. Initial focus: Cancel. Width 30rem with 16px viewport gutters, 20px padding, 14px corners, ink backdrop at 48%. Destructive ink #97323c, filled confirm button with white type and #792530 hover, stacked actions at 420px and below. Errors stay in the dialog; success is announced beside the PC action.

## Behavior and accessibility
- USB and CSV fetch independently. A USB request failure retains the last loaded capture and marks it as potentially stale. Loading, no saved capture, empty selected page and loaded page are distinct. Refresh reads local APIs, not hardware.
- Host USB read time is not measurement time. Individual recorded times and age stay unknown. USB page statistics and sample details cover only the selected storage page; numeric address order is not a timeline. Unchanged captures are not described as new measurements.
- The observation fetch has its own empty, failure, and stale-data notices. Baseline records, changing selected pages and capture gaps can leave omissions; the timeline does not claim complete device history.
- The FreeTec NC7004-675 was tested through the read-only USB path; a local API response is not a hardware connection. Firmware and Wi-Fi remain unverified.
- The secondary CSV detail section uses `kind=live`. Archive charts show up to 50 returned samples; the recent table shows up to 10. Archive statistics describe the entire non-demo dataset. USB history and demo records are excluded.
- Visible 3px keyboard focus, native buttons and disclosure, semantic table headers, polite status announcements and no motion. No external fonts or network assets. No material-specific humidity targets or inferred safety claims.

## Bilingual dashboard and axes
- Default to the last 24 hours, even for an empty archive. Show 1 h, 6 h, 24 h, 7 days, 1 month and 1 year in order. Below 601 px arrange them in two rows of three. Put Recent and USB page in the secondary row below the summary. Keep local times; use de-DE or en-GB formats throughout.
- The red temperature axis adapts to visible extrema with a minimum 0.8 °C span. The blue relative humidity axis includes 10–50% and expands to the next outer multiple of ten on either side. Use the same humidity bounds in CSV charts. Do not clamp readings.
- Show a compact amber note for USB humidity at or below 11%. Keep the status visible during searches and reads. Wrap the German controls on narrow screens, preserving the 44 px touch targets.

- Place the language selector in Settings. Use a white background, 1 px line border, 6 px radius, 10 px horizontal inset, 44 px minimum height and a blue keyboard focus ring. Keep language names in their native forms.
- Preserve the full time axis. Mark compressed plots in the summary, keep the first and last readings and both channels' extrema per time bucket, and break paths across omitted gaps. Use short month/year ticks on annual views.

## Settings and click-only updates (1.0.11)

- The upper-right 46 px gear opens a full Settings view in place of the chart. Back to chart and Escape restore the dashboard and focus the gear. Use modal dialogs only for destructive confirmation and file import.
- Use one 14 px radius instrument panel with a 24 px title on the plot wash. Divide sections by 1 px rules. Give 18 px section headings 24% of the row and 14 px controls the remaining width, with 20 px gaps and 20 × 24 px padding. Stack sections below 901 px, then stack update actions below 601 px. Keep deletion in a separate paper row.
- A 9 px blue dot and a USB-wash notice above the chart identify a new version. Use 12 × 20 px notice padding, a 4 px left rule, a 16 px semibold status, a restart explanation and a blue action with panel-colored type. Show failures in warning ink on panel. Announce progress politely. The installed notice has a dismiss button.
- Use a native checkbox with switch semantics, a 40 × 24 px muted or blue track, a 16 px panel-colored thumb and a 44 px label target; restore the native control in forced colors. Keep update controls out of standalone and bridge views.

- When the local server stops responding, place a single alert between the header and both views. Reuse the failure notice (panel, warning ink, 4 px rule, 12 × 20 px padding, 6 px corners), with a blue 44 px reconnect action that stacks below 601 px. Dim unavailable range, source and export controls to 60% opacity. Keep the last chart inspectable; do not use a blocking overlay or imply a USB fault. Keep settings drafts and keyboard focus intact on background retries.

## Windows launcher feedback

Startup failures use native Windows warning dialogs titled Temperatursensor,
with German first and English below. Keep the red app icon for the launcher,
shortcuts and taskbar. Do not cover the dashboard with a custom splash screen.

## Dashboard 1.0.8
Use the existing Segoe UI stack, 44 px controls, 6 px control corners and 6–20 px wrapping gaps. The selected time is a 17 px tabular readout (14 px on small screens) with its meaning above it. Keep USB timing evidence collapsed. Use local clock boundaries and leave gaps empty. Dark mode uses #0e1926 paper, #162536 panels, #eef5ff text, #b3c5d6 secondary text, #405569 lines, #ff9097 temperature, #83caff humidity and #91e2d3 status. Keep the original red icon.

## Dashboard 1.0.9
The 14 px interval label belongs above the chart. The moving cursor time uses 14 px semibold ink within a 42 px top gutter and stays inside the plot. Preserve the upper-right picker and keyboard equivalents.

## CSV import and chart navigation (1.0.12)

- Place the source selector and desktop-only Import CSV action below the heading in an 8 px wrapping row. Use 14 px controls, 44 px minimum height, 6 px corners, a 1 px line border and panel background. Use the existing blue ink for file actions. Label the download scope beside the two underlined links: CSV and Excel (DE). USB exports cover the selected time window; CSV exports cover the entire selected archive, even when zoomed.
- Keep USB, imported CSV and imported demo readings separate. In CSV mode replace USB ranges with Full period, identify the archive in the heading above the dates, show CSV timestamps in local time with UTC in Time details, and hide USB-only offsets, estimates, addresses, read times and range warnings. After confirmation show the selected archive with an inline, polite result in semibold status ink.
- Show a 13 px muted hint below time plots. No zoom buttons. Wheel and vertical touchpad gestures zoom around the inspected sample. Preserve horizontal gestures, browser zoom and scrolling at the limits. On a focused time plot, use + and − to zoom and 0 to reset. Reselecting the active period restores its full extent.
- Use a native file import dialog, 34 rem maximum width, 16 px viewport gutters, 20 px padding, 14 px radius and the same backdrop as deletion. Focus Choose file first. Wrap filenames, explain the limits and show the offset selector only for FreeTec data. Preview period, destination, readings, duplicates and new count before saving. Use a plot-wash inset with 16 px padding and 8 px corners, a 16 px heading and 21 px tabular counts; stack counts at 480 px and actions at 420 px. Pair blue confirmation with panel-colored type and a neutral Cancel action. Announce progress politely; use warning ink for errors. Never offer to cancel a commit already in flight.

## PC read interval (1.0.14)

Use the existing Settings grid and language selector style (44 px minimum height, 3 px blue focus outline). Place the local USB read interval above Updates. Keep the hardware cadence separate in muted 14 px text and announce save results inline.

## Local diagnostics (1.0.13)

- Keep Reconnect now primary. Below the offline message and action, separate log tools with a 1 px line and 12 px top padding. Repeat them in Settings under Diagnostics log, with Open in Notepad only for a connected local desktop.
- Show the full selectable path in 14 px Consolas or monospace, wrapping without ellipsis. Use 14 px guidance, 8 × 12 px wrapping gaps and 44 px secondary buttons with blue text, panel background, line border and plot-wash hover. Stack actions at 600 px and below. Announce results politely outside the alert, using status ink for success and warning ink for manual recovery.
