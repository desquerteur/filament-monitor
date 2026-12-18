"""Desktop-scoped loopback HTTP API. This is not a LAN or production server."""
import csv
import io
import json
import mimetypes
import os
import subprocess
import secrets
import threading
import socket
from socketserver import TCPServer
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import diagnostics
from .history import csv_window, export_rows, window
from .storage import Store, validate_kind, validate_limit


def make_server(store: Store, *, host="127.0.0.1", port=8766, web_root=None, collection=None, updates=None):
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError("only IPv4 loopback binding is supported")
    root = Path(web_root or Path(__file__).resolve().parent.parent / "web").resolve()

    mutation = threading.Lock()
    upload = threading.Lock()
    preview = None
    closing = threading.Event()
    polling = getattr(collection, "slow_marker", None) is not None
    session = secrets.token_hex(12) if collection else None
    token = secrets.token_urlsafe(32) if callable(getattr(collection, "clear", None)) else None

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def send_bytes(self, status, data, content_type="application/json; charset=utf-8"):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; script-src 'self'; style-src 'self'; "
                             "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)

        def json(self, status, data):
            self.send_bytes(status, json.dumps(data, allow_nan=False).encode("utf-8"))

        def do_GET(self):
            try:
                host_value = self.headers.get("Host", "")
                host_parts = urlsplit("//" + host_value)
                if (host_parts.hostname not in ("localhost", "127.0.0.1")
                        or host_parts.port != self.server.server_address[1]
                        or host_parts.username is not None):
                    self.json(403, {"error": "local Host header required"})
                    return
                target = urlsplit(self.path)
                if target.scheme or target.netloc:
                    raise ValueError("absolute request targets are not supported")
                path = unquote(target.path, errors="strict")
                if "\\" in path or "\x00" in path:
                    raise ValueError("invalid path")
                if path.startswith("/api/"):
                    self.api(path, target.query)
                else:
                    file = (root / path.lstrip("/")).resolve()
                    if file == root:
                        file = root / "index.html"
                    if (not file.is_relative_to(root) or not file.is_file()
                            or any(part.startswith(".") for part in file.relative_to(root).parts)):
                        self.json(404, {"error": "not found"})
                        return
                    content_type = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
                    self.send_bytes(200, file.read_bytes(), content_type)
            except (ValueError, UnicodeError) as exc:
                self.json(400, {"error": str(exc)})
            except OSError:
                self.json(500, {"error": "local file unavailable"})
            except sqlite3.Error as exc:
                diagnostics.error("request_error", exc)
                self.json(500, {"error": "local database unavailable"})

        def api(self, path, query):
            allowed = {
                "/api/status": set(),
                "/api/readings": {"kind", "limit"},
                "/api/stats": {"kind"},
                "/api/usb-snapshot": set(),
                "/api/usb-window": {"start", "end"},
                "/api/usb.csv": {"start", "end", "excel"},
                "/api/csv-window": {"kind", "start", "end"},
                "/api/usb-observations": {"limit"},
                "/api/export.csv": {"kind", "limit", "excel"},
            }
            if path not in allowed:
                self.json(404, {"error": "not found"})
                return
            params = parse_qs(query, keep_blank_values=True, strict_parsing=True)
            if set(params) - allowed[path] or any(len(v) != 1 for v in params.values()):
                raise ValueError("unknown or repeated query parameter")
            excel = params.pop("excel", None)
            if excel is not None and excel != ["de"]:
                raise ValueError("unknown export format")
            if path == "/api/csv-window":
                kind = validate_kind(params.pop("kind", ["live"])[0])
                if params and set(params) != {"start", "end"}:
                    raise ValueError("start and end required")
                self.json(200, csv_window(store, kind, **{k: int(v[0]) for k, v in params.items()}))
                return
            if path in ("/api/usb-window", "/api/usb.csv"):
                if set(params) != {"start", "end"}:
                    raise ValueError("start and end required")
                start, end = int(params["start"][0]), int(params["end"][0])
                if path == "/api/usb.csv":
                    self.export_file(bool(excel), period=(start, end))
                else:
                    self.json(200, window(store, start, end))
                return
            if path == "/api/usb-observations":
                self.json(200, store.usb_observations(limit=int(params.get("limit", ["500"])[0])))
                return
            kind = validate_kind(params.get("kind", ["live"])[0])
            limit = validate_limit(int(params.get("limit", ["500"])[0]))
            if path == "/api/status":
                claim = {}
                identity = getattr(collection, "window_id", None)
                if (identity and not self.headers.get("X-FreeTec-Bridge")
                        and self.headers.get_all("X-FreeTec-Window") == [identity]):
                    collection.window_seen.set()
                    claim["window_claimed"] = collection.window_claimed.is_set()
                self.json(200, {
                    **claim,
                    "device": {"identity": "unknown", "connected": False,
                               "label_model": "FreeTec NC7004-675",
                               "acquisition_verified": False},
                    "collection": collection.status if collection else None,
                    **({"poll_seconds": collection.poll_seconds} if polling else {}),
                    **({"desktop_session": session} if session and not self.headers.get("X-FreeTec-Bridge") else {}),
                    **({"updates": updates.status} if updates and not self.headers.get("X-FreeTec-Bridge") else {}),
                    "awaiting_reset": store.awaiting_reset(),
                    **({"clear_token": token} if token and not self.headers.get("X-FreeTec-Bridge") else {}),
                    "hardware_verified": False, "mode": "local-only",
                    "live_readings": store.count("live"),
                    "demo_readings": store.count("demo"),
                })
            elif path == "/api/readings":
                self.json(200, {"kind": kind, "readings": store.readings(kind=kind, limit=limit)})
            elif path == "/api/stats":
                self.json(200, store.stats(kind=kind))
            elif path == "/api/usb-snapshot":
                self.json(200, store.usb_snapshot())
            else:
                self.export_file(bool(excel), kind=kind, limit=limit if "limit" in params else None)

        def export_file(self, excel, *, kind=None, limit=None, period=None):
            # Spool large exports before sending headers; don't keep a DB reader
            # open while a slow client downloads a year of measurements.
            from tempfile import SpooledTemporaryFile
            from shutil import copyfileobj

            with SpooledTemporaryFile(max_size=1048576) as stream:
                text = io.TextIOWrapper(stream, encoding="utf-8-sig" if excel else "utf-8", newline="")
                try:
                    if period is None:
                        store.export_csv(text, kind=kind, limit=limit, excel=excel)
                    else:
                        writer = csv.writer(text, delimiter=";" if excel else ",")
                        for row in export_rows(store, *period):
                            if excel:
                                row = [str(n).replace(".", ",") if isinstance(n, float) else n for n in row]
                            writer.writerow(row)
                finally:
                    text.detach()
                size = stream.tell()
                stream.seek(0)
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                source = kind or "usb"
                suffix = "-de" if excel else ""
                self.send_header("Content-Disposition", f'attachment; filename="temperatursensor-{source}{suffix}.csv"')
                self.send_header("Content-Length", str(size))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                copyfileobj(stream, self.wfile)

        def csv_upload(self, supplied):
            from .csv_import import MAX_BYTES, InputError, read_csv

            nonlocal preview
            if not upload.acquire(blocking=False):
                self.json(409, {"error": "busy"})
                return
            try:
                self.connection.settimeout(15)
                try:
                    size = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    size = -1
                if not 0 <= size <= MAX_BYTES or len(self.headers.get_all("Content-Length", [])) != 1:
                    self.json(413, {"error": "size"})
                    return
                offset = self.headers.get("X-CSV-Offset")
                confirm = self.headers.get("X-CSV-Preview")
                commit = self.path == "/api/csv/import"
                data = self.rfile.read(size)
                if len(data) != size:
                    self.json(400, {"error": "format"})
                    return
                with mutation:
                    if closing.is_set() or (updates and updates.status["state"] == "installing"):
                        self.json(409, {"error": "busy"})
                        return
                    if not secrets.compare_digest(supplied, token):
                        self.json(403, {"error": "preview"})
                        return
                    if commit and (not confirm or preview != (confirm, offset)):
                        self.json(409, {"error": "preview"})
                        return
                    result = read_csv(store, data, offset=offset, confirm=confirm if commit else None)
                    preview = None if commit else (result["digest"], offset)
                self.json(200, result)
            except InputError as exc:
                self.json(409 if exc.code in ("preview", "busy") else 400, {"error": exc.code, "line": exc.line})
            except (OSError, sqlite3.Error) as exc:
                diagnostics.error("request_error", exc)
                self.json(409, {"error": "busy"})
            finally:
                upload.release()

        def do_POST(self):
            nonlocal token
            open_log = self.path == "/api/diagnostics/open" and updates is not None
            cadence = polling and self.path in ("/api/poll/60", "/api/poll/300")
            retry = self.path == "/api/retry-usb" and callable(getattr(collection, "retry", None))
            setting = updates is not None and self.path in ("/api/updates/on", "/api/updates/off")
            install = updates is not None and self.path == "/api/updates/install"
            importing = self.path in ("/api/csv/preview", "/api/csv/import")
            if (self.command != "POST" or not token or self.headers.get("X-FreeTec-Bridge")
                    or not (cadence or open_log or retry or setting or install or importing or self.path == "/api/clear-usb")):
                self.json(405, {"error": "read-only API"})
                return
            host = self.headers.get("Host")
            port = self.server.server_address[1]
            if (host not in (f"127.0.0.1:{port}", f"localhost:{port}")
                    or self.headers.get_all("Origin") != ["http://" + host]
                    or self.headers.get_all("Host") != [host]
                    or self.headers.get("Transfer-Encoding")
                    or self.headers.get_content_type() != (
                        "application/octet-stream" if importing else "application/json")):
                self.json(403, {"error": "Local confirmation required."})
                return
            if importing:
                supplied = self.headers.get("X-FreeTec-Token", "")
                if not supplied.isascii() or not secrets.compare_digest(supplied, token):
                    self.json(403, {"error": "preview"})
                    return
                self.csv_upload(supplied)
                return
            try:
                self.connection.settimeout(4)
                size = int(self.headers.get("Content-Length", "0"))
                if not 1 <= size <= 128 or len(self.headers.get_all("Content-Length")) != 1:
                    raise ValueError
                data = self.rfile.read(size)
                expected = {"action": "retry"} if retry else {"confirm": "CLEAR USB HISTORY"}
                if cadence:
                    expected = {"seconds": int(self.path.rsplit("/", 1)[1])}
                if open_log:
                    expected = {"action": "open"}
                if install:
                    expected = {"action": "install"}
                if setting:
                    expected = {"updates": self.path.rsplit("/", 1)[1]}
                if len(data) != size or json.loads(data) != expected:
                    raise ValueError
            except (ValueError, OSError):
                self.json(400, {"error": "Explicit action required."})
                return
            with mutation:
                if closing.is_set():
                    self.json(409, {"error": "Closing."})
                    return
                supplied = self.headers.get("X-FreeTec-Token", "")
                if not supplied.isascii() or not secrets.compare_digest(supplied, token):
                    self.json(403, {"error": "Refresh the app and confirm again."})
                    return
                if updates and updates.status["state"] == "installing":
                    self.json(409, {"error": "Installation in progress."})
                    return
                if open_log:
                    # No path or command is supplied by the page. Never serve log bytes.
                    try:
                        log = store.path.parent / "diagnostics.log"
                        if not log.is_file():
                            raise FileNotFoundError
                        subprocess.Popen([Path(os.environ["SystemRoot"]) / "System32" / "notepad.exe", log],
                                         shell=False)
                    except (OSError, KeyError):
                        self.json(503, {"error": "Log unavailable."})
                        return
                    self.json(202, {"opened": True})
                    return
                if install:
                    accepted = updates.request_install()
                    self.json(202 if accepted else 409, updates.status)
                    return
                if setting:
                    try:
                        if updates.set_enabled(expected["updates"] == "on") is False:
                            self.json(409, updates.status)
                            return
                        self.json(200, updates.status)
                    except OSError:
                        self.json(500, {"error": "Could not save setting."})
                    return
                if cadence:
                    try:
                        collection.set_poll_seconds(expected["seconds"])
                        self.json(200, {"poll_seconds": collection.poll_seconds})
                    except OSError:
                        self.json(500, {"error": "Could not save setting."})
                    return
                if retry:
                    collection.retry()
                    self.json(202, {"queued": True})
                    return
                try:
                    removed = collection.clear(store)
                except RuntimeError as exc:
                    self.json(409, {"error": str(exc)})
                    return
                except sqlite3.Error:
                    self.json(500, {"error": "Could not clear the local database."})
                    return
                token = secrets.token_urlsafe(32)
            self.json(200, {"cleared": removed, "device_erased": False})

        do_PUT = do_POST
        do_PATCH = do_POST
        do_DELETE = do_POST
        do_OPTIONS = do_POST

    class LoopbackServer(ThreadingHTTPServer):
        def handle_error(self, request, client_address):
            diagnostics.error("request_error", sys.exception())

        def drain_writes(self):
            # Finish an accepted archive mutation before handing off to setup.
            with mutation:
                closing.set()

        def server_bind(self):
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                self.allow_reuse_address = False
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            # HTTPServer.server_bind calls getfqdn() between bind and listen.
            # A stalled Windows DNS Client can block even a literal loopback IP.
            TCPServer.server_bind(self)
            self.server_name, self.server_port = self.server_address[:2]

    return LoopbackServer(("127.0.0.1", port), Handler)
