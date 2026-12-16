"""Installed Windows app only: stage signed stable releases, apply after clean shutdown."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPO = "desquerteur/filament-monitor"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
VERSION = r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}"


class ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if url.scheme != "https" or url.netloc not in {
            "release-assets.githubusercontent.com", "objects.githubusercontent.com",
        }:
            raise ValueError("Unexpected release redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit):
    request = Request(url, headers={"User-Agent": "Temperatursensor-Windows"})
    with build_opener(ReleaseRedirect).open(request, timeout=15) as response:
        data = response.read(limit + 1)
        if not data or len(data) > limit:
            raise ValueError("Invalid response size")
        return data


def candidate(current, release):
    tag = release["tag_name"]
    if (release["draft"] is not False or release["prerelease"] is not False
            or not re.fullmatch("v" + VERSION, tag)):
        raise ValueError("Not a stable release")
    if tuple(map(int, tag[1:].split("."))) <= tuple(map(int, current.split("."))):
        return None
    name = f"Temperatursensor-{tag[1:]}-x64-Setup.exe"
    base = f"https://github.com/{REPO}/releases/download/{tag}/"
    for asset, limit in ((name, 64 << 20), (name + ".sig", 64)):
        item, = [a for a in release["assets"] if a["name"] == asset]
        if item["browser_download_url"] != base + asset or not 0 < item["size"] <= limit:
            raise ValueError("Unexpected asset")
    return tag[1:], name, base


def installed(folder):
    root = Path(sys.executable).parent.parent
    if sys.platform != "win32" or not (root / "runtime/python314._pth").is_file():
        return None
    return Updates(folder, root)


class Updates:
    def __init__(self, folder, root):
        self.helper = root / "Update.exe"
        self.version = (root / "VERSION").read_text(encoding="ascii").strip()
        if not re.fullmatch(VERSION, self.version):
            raise ValueError("Invalid installed version")
        self.cache = folder / "Updates"
        self.off = folder / "updates.disabled"
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.pending = None
        self.state = "off" if self.off.exists() else "checking"
        self.closed = False

    @property
    def status(self):
        with self.lock:
            return {"version": self.version, "state": self.state,
                    "target": self.pending[0] if self.pending else None}

    def start(self):
        # A detached helper cannot delete its own image while running.
        for path in self.cache.glob("stage-????????/Update.exe"):
            try:
                if not path.parent.is_symlink() and list(path.parent.iterdir()) == [path]:
                    path.unlink()
                    path.parent.rmdir()
            except OSError:
                pass
        with self.lock:
            if self.state != "off":
                self._start()

    def _start(self):
        self.state = "checking"
        self.cancel = threading.Event()
        threading.Thread(target=self._run, args=(self.cancel,), daemon=True).start()

    def set_enabled(self, enabled):
        with self.lock:
            if self.closed or enabled == (self.state != "off"):
                return
            if enabled:
                self.off.unlink(missing_ok=True)
                self._start()
            else:
                self.off.touch()
                self.cancel.set()
                self.state = "off"
                if self.pending:
                    shutil.rmtree(self.pending[1], ignore_errors=True)
                    self.pending = None

    def _run(self, cancel):
        while not cancel.is_set():
            stage = None
            try:
                update = candidate(self.version, json.loads(fetch(LATEST, 1 << 20)))
                if update:
                    version, name, base = update
                    signature = fetch(base + name + ".sig", 64)
                    if cancel.is_set():
                        return
                    payload = fetch(base + name, 64 << 20)
                    if cancel.is_set():
                        return
                    self.cache.mkdir(parents=True, exist_ok=True)
                    stage = Path(tempfile.mkdtemp(prefix="stage-", dir=self.cache))
                    (stage / (name + ".sig")).write_bytes(signature)
                    (stage / name).write_bytes(payload)
                    del payload
                    subprocess.run([self.helper, version, stage], check=True, timeout=30)
                with self.lock:
                    if cancel.is_set():
                        return
                    if update:
                        self.pending = (version, stage)
                        self.state = "ready"
                        stage = None
                        return
                    self.state = "current"
            except Exception:
                with self.lock:
                    if cancel.is_set():
                        return
                    self.state = "unavailable"
            finally:
                if stage:
                    shutil.rmtree(stage, ignore_errors=True)
            if cancel.wait(86400):
                return
            with self.lock:
                if cancel.is_set():
                    return
                self.state = "checking"

    def finish(self):
        # Called after USB/SQLite workers have stopped. The helper waits for the
        # embedded runtime itself to exit before allowing setup to replace it.
        with self.lock:
            self.closed = True
            self.cancel.set()
            if not self.pending or self.off.exists():
                return
            version, stage = self.pending
            helper = stage / "Update.exe"
            try:
                with self.helper.open("rb") as source, helper.open("xb") as target:
                    shutil.copyfileobj(source, target)
                subprocess.Popen([helper, version, stage, str(os.getpid())], cwd=stage)
            except OSError as exc:
                raise RuntimeError("Update konnte nicht gestartet werden.\nCould not start update.") from exc
