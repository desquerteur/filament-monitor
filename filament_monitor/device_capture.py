"""Explicit foreground collection; importing this module does not load a transport."""
from contextlib import contextmanager
import os
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import sleep
from uuid import uuid4

from .storage import Store, canonical_observed_at

DEFAULT_WATCH_INTERVAL = 60
MAX_WATCH_INTERVAL = 86400
_SNAPSHOT_BYTES = 352


class CaptureError(RuntimeError):
    """A fixed, safe-to-display capture failure rather than raw transport details."""


def import_usb_snapshot(store: Store, path: Path, *, observed_at: str) -> int:
    """Import a local file without touching USB or asserting a verified transport."""
    observed_at = canonical_observed_at(observed_at)
    with path.open("rb") as stream:
        payload = stream.read(_SNAPSHOT_BYTES + 1)
    return store.add_usb_snapshot(
        payload, observed_at=observed_at, provenance="operator_imported_capture",
    )


def capture_once(store: Store) -> tuple[str, int]:
    """Perform exactly one bounded native read and persist the validated snapshot."""
    from . import usb_probe

    directory = usb_probe._OPS_ROOT / "captures"
    started = datetime.now(UTC)
    filename = f"freetec-{started:%Y%m%dT%H%M%S%fZ}-{uuid4().hex}.bin"
    try:
        if not directory.resolve().is_relative_to(usb_probe._OPS_ROOT):
            raise CaptureError("Capture directory is outside the local ops folder.")
        directory.mkdir(parents=True, exist_ok=True)
        since_page = getattr(store, "usb_resume_page", lambda: None)()
        payload = usb_probe._capture(directory / filename, latest_page=True, since_page=since_page)
        # After a long battery test the first page may already be full.
        # Only expand a pending-reset read for a non-full, mirrored pointer.
        if (since_page is None and 1 < payload[2] == payload[3] < 255
                and getattr(store, "awaiting_reset", lambda: False)()):
            (directory / filename).unlink(missing_ok=True)
            payload = usb_probe._capture(directory / filename, latest_page=True, since_page=1)
        observed_at = datetime.now(UTC).isoformat(timespec="microseconds")
    except (sqlite3.Error, ValueError):
        raise CaptureError("Could not read the previous native capture position.") from None
    except usb_probe.ProfileError:
        raise CaptureError("No unique matching FreeTec USB logger was available.") from None
    except usb_probe.ProbeTimeout:
        raise CaptureError("FreeTec USB read timed out.") from None
    except usb_probe.ProbeError:
        raise CaptureError("FreeTec USB read failed validation or the logger is busy.") from None
    except (OSError, RuntimeError) as exc:
        if isinstance(exc, CaptureError):
            raise
        raise CaptureError("Could not save the capture in the local ops folder.") from None
    try:
        count = store.add_usb_snapshot(
            payload, observed_at=observed_at, provenance="native_usb_capture",
        )
    except ValueError:
        try:
            if getattr(store, "awaiting_reset", lambda: False)():
                # This is the unique file just published by our worker, never
                # a retained backup or an operator-imported capture.
                (directory / filename).unlink(missing_ok=True)
                raise CaptureError("Waiting for physical reset to page one.") from None
        except (OSError, sqlite3.Error):
            raise CaptureError("Could not verify or remove the rejected capture.") from None
        raise CaptureError("Captured bytes did not decode as a valid native snapshot.") from None
    except (OSError, sqlite3.Error):
        raise CaptureError("Could not save the decoded snapshot to the local database.") from None
    return observed_at, count


@contextmanager
def collector_lock():
    """Share one Windows byte-range lease across CLI and desktop capture loops."""
    if sys.platform != "win32":
        yield
        return
    import msvcrt

    directory = Path(os.environ["LOCALAPPDATA"]) / "FilamentMonitor"
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "collector.lock").open("a+b") as lease:
        lease.seek(0)
        try:
            msvcrt.locking(lease.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError("A FreeTec collector is already open. Close it before starting another.") from None
        yield


def run_collector(store: Store, *, watch: bool = False, interval: int | None = None) -> int:
    try:
        with collector_lock():
            return _collect(store, watch=watch, interval=interval)
    except RuntimeError as exc:
        print(f"Capture failed: {exc}", file=sys.stderr, flush=True)
        return 1


def _collect(store: Store, *, watch: bool = False, interval: int | None = None) -> int:
    """Attempt a capture immediately; a watcher waits after each attempt."""
    if interval is None:
        interval = DEFAULT_WATCH_INTERVAL
    elif not watch:
        raise ValueError("--interval requires --watch")
    if type(interval) is not int or not DEFAULT_WATCH_INTERVAL <= interval <= MAX_WATCH_INTERVAL:
        raise ValueError(f"--interval must be an integer from {DEFAULT_WATCH_INTERVAL} to {MAX_WATCH_INTERVAL}")

    while True:
        try:
            observed_at, count = capture_once(store)
        except CaptureError as exc:
            print(f"Capture failed: {exc}", file=sys.stderr, flush=True)
            if not watch:
                return 1
        else:
            print(f"Captured {count} USB stored records; host observed at {observed_at}.", flush=True)
            if not watch:
                return 0
        # Waiting after completion avoids catch-up bursts or immediate retries.
        sleep(interval)
