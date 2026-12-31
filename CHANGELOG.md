# Changelog

[Download the latest Windows release](https://github.com/desquerteur/filament-monitor/releases/latest) · [All releases](https://github.com/desquerteur/filament-monitor/releases)

FreeTec Monitor became Temperatursensor in 1.0.5. Versions 1.0.2–1.0.4 and 1.0.10 were internal builds, not public releases.

## 1.0.15 · Chart timing after a long disconnect · 2026-12-31

A slightly late USB read no longer stacks a long run of consecutive measurements at the time you reconnected.

### Fixed

- For uninterrupted batches covering at least a day, the chart and CSV export can now use the earlier USB read to estimate times when the later read falls just outside the expected window. Points keep the recording interval set on the logger.
- The app rebuilds the chart from saved USB snapshots. It leaves the original measurements and PC read times untouched. Gaps and inconsistent intervals still prevent this estimate.

## 1.0.14 · Five-minute PC reads · 2026-12-18

Choose how often your computer reads the USB logger without changing the measurements stored on it.

### Added

- **Settings → PC USB reads** offers one minute (default) or five minutes. The app remembers your choice. Reconnecting and **Read now** still trigger a read without waiting for the timer.
- The last known logger interval is listed separately. A logger recording every minute still records every minute, even on battery.

### Fixed

- A five-minute USB measurement interval no longer makes every point look like a gap. Longer interruptions still break the chart line.

## 1.0.13 · Reliable startup in Chrome and Edge · 2026-12-17

The dashboard stays connected when a browser process is already running with the app’s profile.

### Fixed

- A slow browser launch no longer fails after 25 seconds. The app shows a progress message and continues looking for its window for up to 90 seconds without a response.
- When Chrome or Edge handed the window to another process, the local server could stop even though the window was still open. Opening the shortcut again could repeat the failure. The app now tracks its own window independently of the original browser process.

### Added

- Open the [diagnostics log](docs/diagnostics.md) from **Settings**. If the server is offline, select **Copy log path** in the message, press **Win + R**, paste the path and press **Enter**. No log is uploaded.

## 1.0.12 · CSV import, German Excel export and chart navigation · 2026-12-17

Preview a file before saving it and see the imported readings directly on the chart.

### Added

- Import USB exports, FreeTec tables and normalized CSV files from the app window. The preview counts duplicates and new readings. The original USB history stays separate.
- Choose **Excel (DE)** for semicolon-separated columns and decimal commas or **CSV** for the standard format.

### Changed

- The chart no longer needs zoom buttons. Scroll to zoom, press **+** or **−** on the focused chart, or select the same period again to restore the full view.

## 1.0.11 · Server recovery, one-click updates and Settings · 2026-12-17

The dashboard reconnects when the local server returns. Updates start only when you click.

### Fixed

- A single missed window check no longer shuts down the local server. The launcher can recover once after an unexpected backend exit and reuse the existing window.
- If the connection drops, the chart keeps the last readings visible. Retry from the window or reopen the Windows shortcut. A small local diagnostic log records lifecycle events without measurements.

### Changed

- Select the gear at the top right to open **Settings**. Change language, appearance and display offsets, manage updates or find the logger instructions. Deleting PC history still requires separate confirmation.
- Select **Check & install** once. If a newer stable version exists, the app downloads and verifies it, waits for active USB work to finish, installs it and reopens. Your readings and logger settings stay intact.

### Added

- A notice shows the available version and an **Update now** button. Background checks read release information only. If you previously disabled automatic updates, these notifications stay off until you enable them.
- After an update, the app reports the installed version once. If an update fails, it reports the error instead.

## 1.0.9 · Wheel zoom and a single settings panel · 2026-12-16

Scroll over a reading to zoom in and see exactly which period is on screen.

### Added

- Use the mouse wheel over a time chart to zoom in or step back. The buttons still work on touchscreens.
- See the displayed period, a time beside the cursor and a picker for individual readings. Estimates and first PC observations remain distinct; neither is an exact device timestamp.
- Check the theoretical duration from empty at the last verified logging interval under USB details. Actual usable capacity is unknown.

### Changed

- Open the gear for language, appearance, display offsets, signed app updates, manual reset instructions and PC history deletion. A dot marks an update ready to install.
- Clearing the PC archive still requires separate confirmation. The app does not erase the logger or change its sampling interval.

![Temperatursensor chart with sample readings](docs/dashboard-109.png)

## 1.0.8 · Chart zoom, dark mode and CSV export · 2026-12-16

Inspect a temperature spike up close or export the whole period for analysis.

### Added

- Switch to dark mode and zoom in on the charts.
- Adjust temperature and humidity on the USB chart and in its statistics. Display offsets never change stored readings, CSV exports or the logger.
- Export USB history for the selected period as CSV. The file includes every reading in the selection, even when the chart draws fewer points.

### Changed

- Aligned chart ticks make it easier to compare temperature and humidity at the same time.
- Clearer time labels distinguish estimates from the first PC observation. Neither is an exact sensor timestamp.

![Temperatursensor dashboard with sample readings](docs/dashboard-108.png)

## 1.0.7 · Reliable Windows startup · 2026-12-16

Opening a shortcut now brings the dashboard into view or explains why it could not start.

### Fixed

- Starting the local dashboard no longer waits for a reverse DNS lookup.
- A second launch restores a minimized window and moves an off-screen title bar back within reach.
- The launcher reports slow starts, incomplete installations and attempts to open the app during setup in German or English.

If an old taskbar pin still points to `pythonw.exe`, unpin it and pin Temperatursensor again from Start.

## 1.0.6 · Automatic app updates · 2026-12-16

Install this version manually once to receive future stable updates when you close the app.

### Added

- The desktop checks GitHub at launch and every 24 hours while open. Measurements stay on your PC.
- The updater verifies a detached signature and waits for active USB reads to finish before installing on normal exit.
- See the installed version or switch off **Automatic app updates** at the bottom of the dashboard.

## 1.0.5 · Bilingual dashboard and USB reconnect · 2026-12-16

FreeTec Monitor is now **Temperatursensor**. The upgrade keeps your saved readings.

### Added

- Choose German or English. The app remembers your choice.
- Select one of six periods from one hour to one year. The dashboard opens on the last 24 hours.
- Reconnect the logger to start a fresh read automatically, or select **Retry**.

### Changed

- Long views preserve peaks and calculate averages from every reading in the selected period. Import regularly over USB to build up history on your PC.
- Temperature scales adjust to the data. Humidity scales expand beyond 10–50% when needed.
- A red thermometer identifies the app in Start, on the desktop and in the dashboard.

Estimated sample times remain distinct from first PC observations.

## 1.0.1 · Offline reading times · 2026-12-15

Readings recorded while unplugged no longer pile up at reconnect when the app can reconstruct a continuous run.

### Fixed

- **Est.** uses consecutive storage slots, the logging interval and the surrounding PC reads. **PC** marks only the first observation. Exact sensor timestamps remain unknown.
- The dashboard recalculates existing captures when you view them. No reimport or logger reset is needed.

## 1.0.0 · First Windows installer · 2026-12-12

Install FreeTec Monitor for your Windows account and view temperature and humidity from a FreeTec NC7004-675 over USB.

### Added

- View the full selected time window. PC read times are not sensor timestamps.
- Catch up on newly recorded storage pages after reconnecting the logger.
- Clear the PC USB archive after confirmation without erasing the logger.
