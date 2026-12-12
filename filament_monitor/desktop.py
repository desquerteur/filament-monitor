"""Window-scoped FreeTec monitor. No service, scheduled task or startup entry."""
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


class Poller:
    def __init__(self):
        self.status = {"state": "checking"}
        self.stop = threading.Event()
        self.gate = threading.Lock()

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
                try:
                    observed_at, count = capture_once(store)
                except CaptureError as exc:
                    self.status = {"state": "waiting", "message": str(exc)}
                except Exception:
                    self.status = {"state": "waiting", "message": "Local capture failed."}
                else:
                    self.status = {"state": "captured", "observed_at": observed_at, "count": count}
            if self.stop.wait(60):
                return


def app_window(pid):
    user = ctypes.windll.user32
    result = []

    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t)
    def visit(hwnd, _):
        handle = ctypes.c_void_p(hwnd)
        owner = ctypes.c_ulong()
        user.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value == pid and user.IsWindowVisible(handle):
            name = ctypes.create_unicode_buffer(128)
            user.GetClassNameW(handle, name, len(name))
            if name.value == "Chrome_WidgetWin_1":
                result.append(handle)
        return True

    user.EnumWindows(visit, 0)
    return result[0] if result else None


def show_window(folder, activate):
    browser = next((Path(os.environ[key]) / exe
                    for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA") if key in os.environ
                    for exe in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")
                    if (Path(os.environ[key]) / exe).is_file()), None)
    if not browser:
        raise RuntimeError("Install Chrome or Edge to open the monitor window.")
    child = subprocess.Popen([
        str(browser), f"--user-data-dir={folder / 'WindowProfile'}", "--app=http://127.0.0.1:8766/",
        "--no-first-run", "--no-default-browser-check", "--disable-background-mode",
        "--disable-sync", "--disable-extensions", "--window-size=1160,820",
    ])
    deadline = time.monotonic() + 25
    opened = False
    while child.poll() is None:
        handle = app_window(child.pid)
        if handle:
            opened = True
            if ctypes.windll.kernel32.WaitForSingleObject(activate, 0) == 0:
                user = ctypes.windll.user32
                if user.IsIconic(handle):
                    user.ShowWindow(handle, 9)
                user.SetForegroundWindow(handle)
        elif opened or time.monotonic() > deadline:
            break
        time.sleep(0.35)
    if not opened:
        raise RuntimeError("Monitor window could not open. Close any old FreeTec window and retry.")
    try:
        child.wait(timeout=3)
    except subprocess.TimeoutExpired:
        pass  # Never terminate a browser process on the user's behalf.


def main():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateEventW.restype = ctypes.c_void_p
    event = ctypes.c_void_p(kernel.CreateEventW(None, False, False, "Local\\FreeTecMonitor.Activate.v1"))
    already_open = ctypes.get_last_error() == 183
    if not event:
        raise ctypes.WinError()
    try:
        if already_open:
            kernel.SetEvent(event)
            return
        path = default_db_path()
        store = Store(path)
        poller = Poller()
        with collector_lock(), make_server(store, collection=poller) as server:
            worker = threading.Thread(target=poller.run, args=(store,))
            http = threading.Thread(target=server.serve_forever)
            http.start()
            worker.start()
            try:
                show_window(path.parent, event)
            finally:
                poller.stop.set()
                server.shutdown()
                http.join()
                worker.join()  # Complete an in-flight bounded read before releasing the lock.
    finally:
        kernel.CloseHandle(event)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        message = str(exc) if isinstance(exc, RuntimeError) else (
            "Could not start. Check that the local database is writable and port 8766 is free."
        )
        ctypes.windll.user32.MessageBoxW(None, message, "FreeTec Monitor", 0x10)
