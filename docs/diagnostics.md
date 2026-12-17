# Desktop diagnostics

If the dashboard loses contact with the local server, note the time and what
happened just before it (for example, waking the PC or opening the app again).
The log is a local text file, so you can read it even when the server is down.

- **In the app:** open **Settings → Diagnostics log → Open in Notepad**.
- **If the server is offline:** select **Copy log path** in the error message,
  press **Win + R**, paste and press **Enter**. If clipboard access is blocked,
  press **Ctrl + C** while the path is selected.
- **If no window opens:** press **Win + R** and enter
  `%LOCALAPPDATA%\FilamentMonitor\diagnostics.log`.

Times ending in `Z` are UTC. For earlier events, check `diagnostics.log.1`.
If you request support, share only the relevant lines and the app version.
Do not send the whole folder: it also holds the measurement archive.

A `window_slow` event means the browser took at least 24 seconds to show its window.
A `window_delegated` event followed by `window_open` indicates that the
original browser process exited but the app found the window. This is normal.
In older versions, `window_timeout` followed by `server_stop` can indicate
a missed window rather than a crash.

Each line contains a timestamp and an event code. Errors can add a standard
exception type and the last recognized application module and line number.
For example, `thread_error RuntimeError desktop:123` means a background thread
failed with an uncaught exception. It does not by itself identify the cause.
A log ending without a stop event can mean an abrupt exit, but a locked file
or full disk can also leave gaps. A forced termination cannot run Python's
exception hooks.

The desktop writes no readings, device or user IDs, file paths, URLs,
exception messages, thread names or full tracebacks to these files. Existing
Python exception handlers still run independently. Nothing in this log is
uploaded automatically. Timestamps can reveal when the app was in use.

The log rotates at 64 KiB and keeps one previous file. To clear it, close the
app and delete only `diagnostics.log` and `diagnostics.log.1`, if present.
The app creates a new log when it next records an event.
