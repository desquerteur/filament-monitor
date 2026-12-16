"""Window-scoped Temperatursensor. No service, scheduled task or startup entry."""
import ctypes
import os
import subprocess
import threading
import time
from pathlib import Path

from .__main__ import default_db_path
from .device_capture import CaptureError, capture_once, collector_lock
from .server import make_server
from .storage import Store
from .updates import installed


class Poller:
    def __init__(self):
        self.status = {"state": "checking"}
        self.stop = threading.Event()
        self.gate = threading.Lock()
        self.wake = threading.Event()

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
        deadline = time.monotonic() + (60 if connected else 10)
        while not self.stop.is_set():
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
                except Exception:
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
    ctypes.windll.user32.MessageBoxW(None, message, "Temperatursensor", 0x50030)


def app_window(pid=None):
    user = ctypes.windll.user32
    result = []

    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t)
    def visit(hwnd, _):
        handle = ctypes.c_void_p(hwnd)
        owner = ctypes.c_ulong()
        user.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        ours = owner.value == pid if pid is not None else user.GetPropW(handle, WINDOW_MARK)
        if ours and user.IsWindowVisible(handle):
            name = ctypes.create_unicode_buffer(128)
            user.GetClassNameW(handle, name, len(name))
            if name.value == "Chrome_WidgetWin_1":
                result.append(handle)
        return True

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
           "Bitte in zwei Minuten erneut öffnen. Wenn das nicht hilft, Windows neu starten.\n"
           "Temperatursensor is running without a visible window. Startup or a final USB read may still be in progress. "
           "Try opening again in two minutes. If this persists, restart Windows.")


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


def show_window(folder, activate):
    browser = next((Path(os.environ[key]) / exe
                    for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA") if key in os.environ
                    for exe in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")
                    if (Path(os.environ[key]) / exe).is_file()), None)
    if not browser:
        raise RuntimeError("Bitte Chrome oder Edge installieren, um das Programm zu öffnen.\nInstall Chrome or Edge to open the app.")
    env = os.environ.copy()
    env.pop("TEMPERATURSENSOR_READY", None)
    child = subprocess.Popen([
        str(browser), f"--user-data-dir={folder / 'WindowProfile'}", "--app=http://127.0.0.1:8766/",
        "--no-first-run", "--no-default-browser-check", "--disable-background-mode",
        "--disable-sync", "--disable-extensions", "--window-size=1160,820",
    ], env=env)
    deadline = time.monotonic() + 25
    icons = list(window_icons())
    branded = None
    opened = False
    while child.poll() is None:
        handle = app_window(child.pid)
        if handle:
            if branded != handle.value:
                # The browser can replace its initial icon on navigation. Its favicon
                # is the same ICO; set both native window sizes as well.
                for kind, icon in icons:
                    ctypes.windll.user32.SendMessageTimeoutW(
                        handle, 0x0080, kind, icon, 2, 250, None)  # WM_SETICON
                title = ctypes.create_unicode_buffer(128)
                ctypes.windll.user32.GetWindowTextW(handle, title, len(title))
                if title.value == "Temperatursensor":
                    taskbar_identity(handle)
                    ctypes.windll.user32.SetPropW(handle, WINDOW_MARK, 1)
                    branded = handle.value
                    opened = True
                    if present(handle):
                        acknowledge()
                    else:
                        # Do not block window lifetime tracking behind a dialog.
                        threading.Thread(target=notice, daemon=True, args=(
                            "Fenster geöffnet. Bitte Temperatursensor über Alt+Tab auswählen.\n"
                            "Window opened. Select Temperatursensor with Alt+Tab.",)).start()
                elif time.monotonic() > deadline:
                    break
            if ctypes.windll.kernel32.WaitForSingleObject(activate, 0) == 0:
                present(handle)
        elif opened or time.monotonic() > deadline:
            break
        time.sleep(0.35)
    if not opened:
        raise RuntimeError("Kein App-Fenster gefunden. Bitte andere Temperatursensor-Fenster schließen "
                           "und erneut versuchen. Falls kein Fenster sichtbar ist, Windows neu starten.\n"
                           "Could not find the app window. Close other Temperatursensor windows and try again. "
                           "If no window is visible, restart Windows.")
    try:
        child.wait(timeout=3)
    except subprocess.TimeoutExpired:
        pass  # Never terminate a browser process on the user's behalf.


def main():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateEventW.restype = ctypes.c_void_p
    event = ctypes.c_void_p(kernel.CreateEventW(None, False, False, ACTIVATE))
    already_open = ctypes.get_last_error() == 183
    if not event:
        raise ctypes.WinError()
    try:
        if already_open:
            activate_existing(event)
            return
        path = default_db_path()
        store = Store(path)
        poller = Poller()
        updates = installed(path.parent)
        with collector_lock(), make_server(store, collection=poller, updates=updates) as server:
            worker = threading.Thread(target=poller.run, args=(store,))
            http = threading.Thread(target=server.serve_forever)
            http.start()
            worker.start()
            try:
                if updates:
                    updates.start()
                try:
                    show_window(path.parent, event)
                except RuntimeError as exc:
                    notice(str(exc))
                    return
            finally:
                poller.close()
                server.shutdown()
                http.join()
                worker.join()  # Complete an in-flight bounded read before releasing the lock.
        if updates:
            updates.finish()
    finally:
        kernel.CloseHandle(event)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        message = ("Eine USB-Aufzeichnung läuft bereits.\nA USB collector is already running." if str(exc).startswith("A FreeTec collector") else
                   str(exc)) if isinstance(exc, RuntimeError) else (
            "Start fehlgeschlagen. Bitte Schreibzugriff auf die Datenbank und Port 8766 prüfen.\nCould not start. Check database write access and port 8766."
        )
        notice(message)
