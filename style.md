# Filament Monitor visual system

## Intent and design review
A local workshop instrument for inspecting filament-box temperature and relative humidity, not a cloud service. The primary surface is a two-channel history plot with paired latest-recorded readings. It must not imply a verified device or an active sensor.

Initial concept: floating status cards. Revised before implementation: one integrated instrument panel with a pale blue plotting area and aligned channel readouts, avoiding a generic SaaS card grid. Borders separate actual functions; no decorative counters, gradients, remote images, or animations.

## Tokens
- Paper: `#f5f7fa` — application background.
- Panel: `#ffffff` — instrument surface.
- Ink: `#17324d` — primary text, controls, temperature trace.
- Plot: `#edf3f8` — graph background.
- Blue: `#1765a6` — humidity trace and keyboard focus.
- Warning: `#765000` on `#fff2cd` — unverified hardware notice.
- Secondary text: `#526477`; borders: `#c6d3df`.

## Type
Local `Segoe UI`, `Helvetica Neue`, Arial, sans-serif. Body 16px with 1.5 line height; heading responsive 28–40px, medium weight; readouts 40–64px with tabular numerals. Labels use sentence case. No external fonts or network assets.

## Layout
Left-aligned, maximum content width 1120px, centered on the viewport. Desktop pairs the two channels; mobile stacks them without horizontal page scrolling. Plot panels stay inside a single instrument surface. The recording ledger has its own horizontal scroll region if necessary. Spacing scale: 4, 8, 12, 16, 24, 32, 48px. Main panel radius 14px; controls 6px. Minimum touch target 44px.

```text
Title / local-only context                    Refresh
Hardware verification notice
+ Latest recorded time / data connection --------------+
| Temperature readout        | Humidity readout        |
| Temperature history        | Humidity history        |
| Stored min / mean / max    | Stored min / mean / max |
+-----------------------------------------------------+
Recent readings ledger                      Export CSV
```

## Behavior and accessibility
- Live dataset only. Never creates or inserts demo readings.
- Empty, loading, stale, and backend-unreachable states are explicit.
- Label identifies FreeTec NC7004-675. USB protocol, firmware and Wi-Fi remain unverified regardless of API availability.
- All fetches and CSV export request `kind=live`; a local API response is not a device connection.
- Charts show only returned records, with a latest-50 preview, units and scale labels. The latest 10 records are available in a semantic table. Summary statistics refer to all stored live readings, not merely the chart preview.
- Visible 3px keyboard focus, native buttons, readable contrast, polite refresh announcements, no motion. Charts have text descriptions. No material-specific humidity targets or inferred safety claims.
