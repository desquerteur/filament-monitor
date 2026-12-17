# Desktop diagnostics

If the dashboard loses contact with the local server, note the time and what
happened just before it (for example, waking the PC or opening the app again).
The log is a local text file, so you can read it even when the server is down.

1. Press **Win + R**, enter `%LOCALAPPDATA%\FilamentMonitor` and press **Enter**.
2. Open `diagnostics.log` in Notepad. Times ending in `Z` are UTC, not local
   time. If the incident predates the first line, check `diagnostics.log.1`.
3. If you request support, share only the relevant lines and the app version.
   Do not send the whole folder: it also holds the measurement archive.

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
