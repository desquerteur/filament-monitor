"""Best-effort local desktop events. Never format caller-supplied text."""
import sqlite3
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

_MAX_BYTES = 64 * 1024
_EVENTS = {
    "app_start", "app_stop", "app_error", "activate_existing",
    "server_start", "server_stop", "server_error", "request_error",
    "window_open", "window_close", "window_error", "update_handoff",
    "window_slow", "window_reused", "window_delegated", "window_missing", "window_recovered", "window_timeout",
    "backend_recovered", "server_restarting", "update_cancelled",
    "poller_error", "process_error", "thread_error",
}
_MODULES = {f"filament_monitor.{name}": name for name in (
    "desktop", "server", "updates", "storage", "history", "device_capture", "freetec", "usb_probe",
)}
_ERRORS = {kind: kind.__name__ for kind in (
    RuntimeError, TypeError, ValueError, KeyError, AttributeError, MemoryError,
    OSError, PermissionError, FileNotFoundError, TimeoutError, ConnectionResetError,
    ConnectionAbortedError, BrokenPipeError, sqlite3.OperationalError, sqlite3.DatabaseError,
)}
_path: Path | None = None
_lock = threading.Lock()


def _write(event: str, exc: BaseException | None) -> None:
    try:
        path = _path
        if path is None or type(event) is not str or event not in _EVENTS:
            return
        line = f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ} {event}"
        if exc is not None:
            line += " " + _ERRORS.get(type(exc), "Exception")
            tb = exc.__traceback__
            location = ""
            while tb:
                # The desktop entry point runs as __main__ with its package spec.
                namespace = tb.tb_frame.f_globals
                module = _MODULES.get(getattr(namespace.get("__spec__"), "name", None))
                if module:
                    location = f" {module}:{tb.tb_lineno}"
                tb = tb.tb_next
            line += location
        data = (line + "\n").encode("ascii")
        with _lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.stat().st_size + len(data) > _MAX_BYTES:
                path.replace(path.with_suffix(".log.1"))
            with path.open("ab") as stream:
                stream.write(data)
    except Exception:
        # A locked file, full disk or failing exception object must not affect recovery.
        pass


def record(event: str) -> None:
    _write(event, None)


def error(event: str, exc: BaseException) -> None:
    _write(event, exc)


def install(folder: Path) -> None:
    """Enable diagnostics before desktop startup; keep existing exception handlers."""
    global _path
    try:
        _path = Path(folder) / "diagnostics.log"
        process_hook = sys.excepthook
        thread_hook = threading.excepthook

        def process_failure(kind, exc, tb):
            error("process_error", exc)
            process_hook(kind, exc, tb)

        def thread_failure(args):
            if args.exc_type is not SystemExit:
                error("thread_error", args.exc_value)
            thread_hook(args)

        if getattr(process_hook, "_monitor_hook", False) is not True:
            process_failure._monitor_hook = True
            sys.excepthook = process_failure
        if getattr(thread_hook, "_monitor_hook", False) is not True:
            thread_failure._monitor_hook = True
            threading.excepthook = thread_failure
    except Exception:
        # Diagnostics are optional even when the desktop cannot initialize.
        pass
