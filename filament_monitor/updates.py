"""Installed Windows app only: quiet notices and an explicit, signed update transaction."""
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
        self.timer = None
        self.generation = 0
        self.enabled = not self.off.exists()
        self.pending = self.target = None
        self.ready = threading.Event()
        self.state = "checking" if self.enabled else "off"
        self.closed = False
        # A receipt is data only. It never authorizes or resumes installation.
        self.receipt = folder / "update-requested"
        self.install_failed = False
        self.upgraded = (root / "UPGRADED").is_file()
        try:
            requested = self.receipt.read_text(encoding="ascii").strip()
            if re.fullmatch(VERSION, requested):
                self.install_failed = (tuple(map(int, requested.split("."))) >
                                       tuple(map(int, self.version.split("."))))
                if not self.install_failed:
                    self.upgraded = True
                    self.receipt.unlink(missing_ok=True)
        except (OSError, UnicodeError):
            pass

    @property
    def status(self):
        with self.lock:
            return {"version": self.version, "state": self.state, "enabled": self.enabled,
                    "target": self.target, "install_failed": self.install_failed,
                    "installed": self.version if self.upgraded and not self.install_failed else None}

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
            if self.enabled and not self.closed:
                self._schedule(0)

    def _schedule(self, delay):
        if self.timer:
            self.timer.cancel()
        self.timer = threading.Timer(delay, self._notice, args=(self.generation,))
        self.timer.daemon = True
        self.timer.start()

    def _notice(self, generation):
        # Metadata only. This worker has no download or installation path.
        with self.lock:
            if self.closed or not self.enabled or generation != self.generation:
                return
            self.state = "checking"
        try:
            update = candidate(self.version, json.loads(fetch(LATEST, 1 << 20)))
            state = "available" if update else "current"
        except Exception:
            state, update = "unavailable", None
        with self.lock:
            if generation == self.generation and not self.closed:
                self.target = update[0] if update else None
                self.state = state
                self._schedule(86400)

    BUSY = {"searching", "downloading", "verifying", "installing"}

    def set_enabled(self, enabled):
        with self.lock:
            if self.closed or self.state in self.BUSY:
                return False
            if enabled != self.enabled:
                if enabled:
                    self.off.unlink(missing_ok=True)
                else:
                    self.off.touch()
                self.enabled = enabled
                self.generation += 1
                if self.timer:
                    self.timer.cancel()
                self.target = None
                self.state = "checking" if enabled else "off"
                if enabled:
                    self._schedule(0)
            return True

    def request_install(self):
        # Only the protected POST starts this thread. Supersede any slow notice
        # request without waiting for DNS or letting it overwrite the result.
        with self.lock:
            if self.closed or self.state in self.BUSY:
                return False
            self.generation += 1
            if self.timer:
                self.timer.cancel()
            self.state = "searching"
            self.install_failed = False
            self.target = None
            threading.Thread(target=self._install, daemon=True).start()
            return True

    def _progress(self, state, target=None):
        with self.lock:
            if self.closed:
                return False
            self.state = state
            self.target = target
            if state not in self.BUSY and self.enabled:
                self._schedule(86400)
            return True

    def _install(self):
        stage = None
        try:
            update = candidate(self.version, json.loads(fetch(LATEST, 1 << 20)))
            if not update:
                self._progress("current")
                return
            version, name, base = update
            if not self._progress("downloading", version):
                return
            signature = fetch(base + name + ".sig", 64)
            if len(signature) != 64 or self.closed:
                raise ValueError("Invalid signature or cancelled request")
            payload = fetch(base + name, 64 << 20)
            if not self._progress("verifying", version):
                return
            self.cache.mkdir(parents=True, exist_ok=True)
            stage = Path(tempfile.mkdtemp(prefix="stage-", dir=self.cache))
            (stage / (name + ".sig")).write_bytes(signature)
            (stage / name).write_bytes(payload)
            del payload
            subprocess.run([self.helper, version, stage], check=True, timeout=30)
            with self.helper.open("rb") as source, (stage / "Update.exe").open("xb") as target:
                shutil.copyfileobj(source, target)
            with self.lock:
                if self.closed:
                    return
                self.pending = (version, stage)
                stage = None
                self.state = "installing"
                self.ready.set()
        except Exception:
            self._progress("failed")
        finally:
            if stage:
                shutil.rmtree(stage, ignore_errors=True)

    def abort_close(self):
        with self.lock:
            self.ready.clear()
            if self.pending:
                shutil.rmtree(self.pending[1], ignore_errors=True)
                self.pending = None
            self.state = "failed"
            if self.enabled:
                self._schedule(86400)

    def finish(self, *, handoff=False):
        # Normal close never installs. The desktop authorizes the handoff only
        # after seeing ready and draining USB and SQLite workers.
        with self.lock:
            self.closed = True
            self.generation += 1
            if self.timer:
                self.timer.cancel()
            if not self.pending:
                return
            version, stage = self.pending
            self.pending = None
            if not handoff:
                shutil.rmtree(stage, ignore_errors=True)
                return
            try:
                self.receipt.write_text(version, encoding="ascii")
                subprocess.Popen([stage / "Update.exe", version, stage, str(os.getpid())], cwd=stage)
            except OSError as exc:
                shutil.rmtree(stage, ignore_errors=True)
                raise RuntimeError("Update konnte nicht gestartet werden.\nCould not start update.") from exc
