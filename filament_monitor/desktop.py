"""Window-scoped Temperatursensor. No service, scheduled task or startup entry."""
import ctypes
import os
import secrets
import subprocess
import threading
import time
from pathlib import Path

from . import diagnostics
from .__main__ import default_db_path
from .device_capture import CaptureError, capture_once, collector_lock
from .server import make_server
from .storage import Store
from .updates import installed


class Poller:
    def __init__(self, directory=None):
        self.slow_marker = directory / "usb-five-minutes" if directory else None
        self.poll_seconds = 300 if self.slow_marker and self.slow_marker.is_file() else 60
        # Only the launched page can extend the window-discovery grace period.
        label = os.environ.pop("TEMPERATURSENSOR_WINDOW", "")
        self.window_id = (label if len(label) == 24 and all(c in "0123456789abcdef" for c in label)
                          else secrets.token_hex(12))
        self.window_seen = threading.Event()
        self.window_claimed = threading.Event()
        self.status = {"state": "checking"}
        self.stop = threading.Event()
        self.gate = threading.Lock()
        self.paused = threading.Event()
        self.wake = threading.Event()

    def set_poll_seconds(self, seconds):
        # A local preference only. Never send a configuration report to USB.
        if self.slow_marker is None or seconds not in (60, 300):
            raise ValueError("Unsupported PC read interval")
        if seconds == 300:
            self.slow_marker.touch(exist_ok=True)
        else:
            self.slow_marker.unlink(missing_ok=True)
        self.poll_seconds = seconds

    def retry(self):
        # A burst of clicks queues at most one attempt behind the current read.
        self.wake.set()

    def close(self):
        self.stop.set()
        self.wake.set()

    @staticmethod
    def present():
        # A path is only a wake-up hint. The isolated worker still validates
        # the full profile and opens a fresh handle for each capture.
        from .usb_probe import _WindowsHid
        try:
            return len(list(_WindowsHid().candidate_paths())) == 1
        except Exception:
            return None

    def wait_for_change(self, connected):
        previous = True if connected else self.present()
        started = time.monotonic()
        deadline = started + 10
        while not self.stop.is_set():
            if connected:
                deadline = started + self.poll_seconds
            left = deadline - time.monotonic()
            if left <= 0 or self.wake.wait(min(3, left)):
                return
            hint = self.present()
            if hint is not None and hint != previous:
                return
            if hint is False and not connected:
                # An absent device needs no worker process on every check.
                deadline = time.monotonic() + 10


    def clear(self, store):
        # Serialize the complete capture (including persistence) against deletion.
        if not self.gate.acquire(timeout=3):
            raise RuntimeError("Capture in progress. Try again when it finishes.")
        try:
            count = store.clear_usb()
            self.status = {"state": "waiting", "message": "History cleared. Waiting for new records."}
            return count
        finally:
            self.gate.release()

    def run(self, store):
        while not self.stop.is_set():
            if self.paused.is_set():
                self.stop.wait(0.25)
                continue
            with self.gate:
                if self.stop.is_set():
                    return
                self.wake.clear()
                self.status = {"state": "checking"}
                if self.present():
                    self.status = {"state": "reading"}
                try:
                    observed_at, count = capture_once(store)
                except CaptureError as exc:
                    self.status = {"state": "waiting", "message": str(exc)}
                except Exception as exc:
                    diagnostics.error("poller_error", exc)
                    self.status = {"state": "waiting", "message": "Local capture failed."}
                else:
                    self.status = {"state": "captured", "observed_at": observed_at, "count": count}
            self.wait_for_change(self.status["state"] == "captured")


WINDOW_MARK = "EpicNori.Temperatursensor.Window.v1"
ACTIVATE = "Local\\FreeTecMonitor.Activate.v1"


def acknowledge():
    """Release only this shortcut's watchdog, not all concurrent launches."""
    name = os.environ.pop("TEMPERATURSENSOR_READY", "")
    if not name.startswith("Local\\Temperatursensor.Ready."):
        return
    kernel = ctypes.windll.kernel32
    kernel.OpenEventW.restype = ctypes.c_void_p
    signal = ctypes.c_void_p(kernel.OpenEventW(2, False, name))
    if signal:
        kernel.SetEvent(signal)
        kernel.CloseHandle(signal)


def notice(message):
    acknowledge()
    ctypes.windll.user32.MessageBoxW(None, message + "\n\n%LOCALAPPDATA%\\FilamentMonitor\\diagnostics.log", "Temperatursensor", 0x50030)


def app_window(launch=None):
    user = ctypes.windll.user32
    result = []

    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t)
    def visit(hwnd, _):
        handle = ctypes.c_void_p(hwnd)
        if not user.IsWindowVisible(handle):
            return True
        marked = user.GetPropW(handle, WINDOW_MARK)
        if not marked and not launch:
            return True
        name = ctypes.create_unicode_buffer(128)
        user.GetClassNameW(handle, name, len(name))
        if name.value != "Chrome_WidgetWin_1":
            return True
        if not marked:
            # Browser shortcuts can exit immediately and delegate to an existing
            # process. A plain title or a process ID is not a window identity.
            title = ctypes.create_unicode_buffer(256)
            user.GetWindowTextW(handle, title, len(title))
            if f"Temperatursensor [{launch}]" not in title.value:
                return True
        result.append(handle)
        return False

    user.EnumWindows(visit, 0)
    return result[0] if result else None


def present(handle):
    """Restore a reachable title bar and confirm actual foreground ownership."""
    from ctypes.wintypes import RECT
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = ctypes.c_void_p
    user.MonitorFromRect.restype = ctypes.c_void_p
    if user.IsHungAppWindow(handle) or not user.IsWindowVisible(handle):
        return False
    if user.IsIconic(handle):
        user.ShowWindowAsync(handle, 9)
        time.sleep(0.12)
    if user.IsIconic(handle):
        return False
    rect = RECT()
    if not user.GetWindowRect(handle, ctypes.byref(rect)):
        return False
    title = RECT(rect.left + 40, rect.top + 6, rect.right - 40, rect.top + 32)
    if not user.MonitorFromRect(ctypes.byref(title), 0):
        work = RECT()
        if not user.SystemParametersInfoW(48, 0, ctypes.byref(work), 0):
            return False
        user.ShowWindowAsync(handle, 9)
        if not user.SetWindowPos(handle, None, work.left + 8, work.top + 8,
                                 min(1160, work.right - work.left - 16),
                                 min(820, work.bottom - work.top - 16), 0x4014):
            return False
        time.sleep(0.12)
    user.SetForegroundWindow(handle)
    for _ in range(6):
        if (user.GetForegroundWindow() == handle.value and not user.IsIconic(handle)
                and user.GetWindowRect(handle, ctypes.byref(rect))
                and user.MonitorFromRect(ctypes.byref(rect), 0)):
            return True
        time.sleep(0.05)
    return False


def activate_existing(event):
    # This click originated in the foreground. Try directly instead of assuming
    # the process that owns the event is still servicing a window.
    ctypes.windll.kernel32.SetEvent(event)
    for _ in range(20):
        handle = app_window()
        if handle:
            if present(handle):
                acknowledge()
                return
            notice("Fenster nicht erreichbar. Bitte Temperatursensor über Alt+Tab auswählen oder den virtuellen Desktop prüfen.\n"
                   "Could not bring the window forward. Select Temperatursensor with Alt+Tab or check your virtual desktop.")
            return
        time.sleep(0.15)
    notice("Temperatursensor läuft ohne sichtbares Fenster. Start oder USB-Abschluss kann noch dauern. "
           "Bitte in zwei Minuten erneut öffnen. Falls nötig, das alte App-Fenster schließen und die Verknüpfung erneut öffnen.\n"
           "Temperatursensor is running without a visible window. Startup or a final USB read may still be in progress. "
           "Try opening again in two minutes. If needed, close the old app window and reopen the shortcut.")


def taskbar_identity(handle):
    """Give only our dedicated app window its own Windows taskbar identity."""
    import sys
    from uuid import UUID

    runtime = Path(sys.executable)
    if not (runtime.parent / "python314._pth").is_file():
        return  # A development checkout needs its working directory to start.
    # IPropertyStore::SetValue on the HWND, not the browser profile or process.
    pointer = ctypes.c_void_p
    store = pointer()
    iid = UUID("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99").bytes_le
    if ctypes.windll.shell32.SHGetPropertyStoreForWindow(handle, iid, ctypes.byref(store)) != 0:
        return
    table = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(pointer))).contents
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, pointer)(table[2])
    set_value = ctypes.WINFUNCTYPE(ctypes.c_long, pointer, pointer, pointer)(table[6])

    class StringValue(ctypes.Structure):
        # PROPVARIANT: VT_LPWSTR, three reserved words, union (two pointer slots).
        _fields_ = [("vt", ctypes.c_uint64), ("text", ctypes.c_wchar_p), ("pad", pointer)]

    try:
        fmt = UUID("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3").bytes_le
        icon = runtime.parent.parent / "web" / "thermometer-red.ico"
        # Set the relaunch properties before AppUserModelID triggers shell refresh.
        launcher = runtime.parent.parent / "Temperatursensor.exe"
        for pid, text in ((2, f'"{launcher}"'),
                          (3, f"{icon},0"), (4, "Temperatursensor"),
                          (5, "EpicNori.Temperatursensor")):
            key = ctypes.create_string_buffer(fmt + pid.to_bytes(4, "little"))
            if set_value(store, key, ctypes.byref(StringValue(31, text, None))) != 0:
                break
    finally:
        release(store)


def window_icons():
    """Load process-owned small and large icons for the dedicated browser window."""
    user = ctypes.windll.user32
    user.LoadImageW.restype = ctypes.c_void_p
    path = str(Path(__file__).resolve().parent.parent / "web" / "thermometer-red.ico")
    for kind, metric in ((0, 49), (1, 11)):  # ICON_SMALL / ICON_BIG
        size = user.GetSystemMetrics(metric)
        icon = user.LoadImageW(None, path, 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
        if icon:
            yield kind, ctypes.c_void_p(icon)


def show_window(folder, activate, updates=None, poller=None):
    browser = next((Path(os.environ[key]) / exe
                    for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA") if key in os.environ
                    for exe in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")
                    if (Path(os.environ[key]) / exe).is_file()), None)
    if not browser:
        raise RuntimeError("Bitte Chrome oder Edge installieren, um das Programm zu öffnen.\nInstall Chrome or Edge to open the app.")
    env = os.environ.copy()
    env.pop("TEMPERATURSENSOR_READY", None)
    # A previous backend may have gone away without closing its browser.
    # Reuse only a window carrying our marker, never by title alone.
    leftover = app_window()
    if leftover:
        diagnostics.record("window_reused")
    launch = poller.window_id if poller else secrets.token_hex(12)
    child = None if leftover else subprocess.Popen([
        str(browser), f"--user-data-dir={folder / 'WindowProfile'}", f"--app=http://127.0.0.1:8766/#launch-{launch}",
        "--no-first-run", "--no-default-browser-check", "--disable-background-mode",
        "--disable-sync", "--disable-extensions", "--window-size=1160,820",
    ], env=env)
    started = time.monotonic()
    deadline = started + 90
    slow_notice = False
    icons = list(window_icons())
    branded = None
    opened = False
    closing_at = None
    handoff = False
    missing = 0
    close_timeout = None
    while True:
        watch_label = not branded or missing or (poller and not poller.window_claimed.is_set())
        handle = app_window(launch if watch_label else None)
        if not handle and branded:
            # EnumWindows/visibility can miss a still-live HWND during resume.
            previous = ctypes.c_void_p(branded)
            if ctypes.windll.user32.IsWindow(previous) and ctypes.windll.user32.GetPropW(previous, WINDOW_MARK):
                handle = previous
        if handle:
            if missing:
                diagnostics.record("window_recovered")
                missing = 0
                if branded == handle.value and not ctypes.windll.user32.GetPropW(handle, WINDOW_MARK):
                    branded = None
                if poller and branded == handle.value:
                    poller.window_claimed.set()
            if poller:
                poller.window_seen.clear()
            if branded != handle.value:
                # The browser can replace its initial icon on navigation. Its favicon
                # is the same ICO; set both native window sizes as well.
                for kind, icon in icons:
                    ctypes.windll.user32.SendMessageTimeoutW(
                        handle, 0x0080, kind, icon, 2, 250, None)  # WM_SETICON
                marked = ctypes.windll.user32.SetPropW(handle, WINDOW_MARK, 1)
                if marked or (poller and not leftover):
                    # A blocked property write must not shut down a live page.
                    # Keep matching its launch label; closing still requires the mark.
                    if child and child.poll() is not None:
                        diagnostics.record("window_delegated")
                    if poller and marked:
                        poller.window_claimed.set()
                    if marked:
                        taskbar_identity(handle)
                    branded = handle.value
                    opened = True
                    diagnostics.record("window_open")
                    if os.environ.get("TEMPERATURSENSOR_RECOVERED") == "1" or present(handle):
                        acknowledge()
                    else:
                        # Do not block window lifetime tracking behind a dialog.
                        threading.Thread(target=notice, daemon=True, args=(
                            "Fenster geöffnet. Bitte Temperatursensor über Alt+Tab auswählen.\n"
                            "Window opened. Select Temperatursensor with Alt+Tab.",)).start()
                elif time.monotonic() > deadline:
                    diagnostics.record("window_timeout")
                    break
            if opened and updates and updates.ready.is_set() and not handoff:
                if closing_at is None:
                    # Keep status visible and stop scheduling further reads.
                    poller.paused.set()
                    closing_at = time.monotonic() + 2.5
                if time.monotonic() >= closing_at and not poller.gate.locked():
                    if close_timeout is None:
                        close_timeout = time.monotonic() + 10
                    # Only the dedicated, marked top-level window, regardless of owner PID.
                    if handle.value == branded and ctypes.windll.user32.GetPropW(handle, WINDOW_MARK):
                        handoff = bool(ctypes.windll.user32.PostMessageW(handle, 0x0010, 0, 0))
            if close_timeout and time.monotonic() >= close_timeout:
                # A browser can decline a close. Resume USB instead of waiting forever.
                updates.abort_close()
                poller.paused.clear()
                poller.retry()
                closing_at = close_timeout = None
                handoff = False
                diagnostics.record("update_cancelled")
            if ctypes.windll.kernel32.WaitForSingleObject(activate, 0) == 0:
                present(handle)
        elif opened:
            # Count consecutive misses rather than elapsed wall time across sleep.
            missing += 1
            if missing == 1:
                diagnostics.record("window_missing")
            if poller:
                poller.window_claimed.clear()
                if poller.window_seen.is_set():
                    # Ask the still-polling page to identify a replacement HWND.
                    poller.window_seen.clear()
                    missing = 1
            if missing >= 8:
                diagnostics.record("window_close")
                break
        else:
            now = time.monotonic()
            if poller and poller.window_seen.is_set():
                poller.window_seen.clear()
                deadline = max(deadline, now + 10)
            if now > deadline:
                diagnostics.record("window_timeout")
                break
            if not slow_notice and now - started >= 24:
                # A cold browser can outlast the shortcut watchdog. Keep looking
                # even if the user dismisses the progress message.
                slow_notice = True
                diagnostics.record("window_slow")
                threading.Thread(target=notice, daemon=True, args=(
                    "Der Browser startet noch. Bitte kurz warten.\n"
                    "The browser is still starting. Please wait.",)).start()
        time.sleep(0.35)
    if not opened:
        raise RuntimeError("Kein App-Fenster gefunden. Bitte andere Temperatursensor-Fenster schließen "
                           "und erneut versuchen. Danach die Verknüpfung erneut öffnen.\n"
                           "Could not find the app window. Close other Temperatursensor windows and try again. "
                           "Then open the shortcut again.")
    if child is None:
        # A reused profile has no Popen handle; give it time to release the profile.
        if handoff:
            time.sleep(1)
        return handoff
    try:
        child.wait(timeout=3)
    except subprocess.TimeoutExpired:
        # Never terminate a browser process on the user's behalf.
        if handoff:
            try:
                child.wait(timeout=12)
            except subprocess.TimeoutExpired:
                raise RuntimeError("Update abgebrochen. Bitte erneut versuchen.\n"
                                   "Window still closing. Please retry the update.") from None
    return handoff


def serve(server, stop):
    """Retry a failed request loop on the existing, exclusively bound listener."""
    server.timeout = 0.5
    while not stop.is_set():
        try:
            server.handle_request()
        except Exception as exc:
            diagnostics.error("server_error", exc)
            if not stop.wait(0.5):
                diagnostics.record("server_restarting")


def main():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateEventW.restype = ctypes.c_void_p
    event = ctypes.c_void_p(kernel.CreateEventW(None, False, False, ACTIVATE))
    already_open = ctypes.get_last_error() == 183
    if not event:
        raise ctypes.WinError()
    try:
        if already_open:
            diagnostics.record("activate_existing")
            activate_existing(event)
            return
        path = default_db_path()
        store = Store(path)
        poller = Poller(path.parent)
        updates = installed(path.parent)
        with collector_lock(), make_server(store, collection=poller, updates=updates) as server:
            worker = threading.Thread(target=poller.run, args=(store,))
            http = threading.Thread(target=serve, args=(server, poller.stop))
            http.start()
            diagnostics.record("server_start")
            worker.start()
            try:
                if updates:
                    updates.start()
                try:
                    handoff = show_window(path.parent, event, updates, poller)
                except RuntimeError as exc:
                    diagnostics.error("window_error", exc)
                    if updates:
                        updates.finish()
                    notice(str(exc))
                    return
            finally:
                poller.close()
                http.join()
                diagnostics.record("server_stop")
                server.drain_writes()
                worker.join()  # Complete an in-flight bounded read before releasing the lock.
        if updates:
            if handoff:
                diagnostics.record("update_handoff")
            updates.finish(handoff=handoff)
    finally:
        kernel.CloseHandle(event)


if __name__ == "__main__":
    diagnostics.install(default_db_path().parent)
    diagnostics.record("app_start")
    if os.environ.get("TEMPERATURSENSOR_RECOVERED") == "1":
        diagnostics.record("backend_recovered")
    try:
        main()
    except Exception as exc:
        diagnostics.error("app_error", exc)
        message = ("Eine USB-Aufzeichnung läuft bereits.\nA USB collector is already running." if str(exc).startswith("A FreeTec collector") else
                   str(exc)) if isinstance(exc, RuntimeError) else (
            "Start fehlgeschlagen. Bitte Schreibzugriff auf die Datenbank und Port 8766 prüfen.\nCould not start. Check database write access and port 8766."
        )
        if app_window() and os.environ.get("TEMPERATURSENSOR_RECOVERED") != "1":
            raise
        notice(message)
    finally:
        diagnostics.record("app_stop")
