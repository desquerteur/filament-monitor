"""Read-only loopback HTTP API. This is not a LAN or production server."""
import io
import json
import mimetypes
import socket
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .storage import Store, validate_kind, validate_limit


def make_server(store: Store, *, host="127.0.0.1", port=8766, web_root=None, collection=None):
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError("only IPv4 loopback binding is supported")
    root = Path(web_root or Path(__file__).resolve().parent.parent / "web").resolve()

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
            except sqlite3.Error:
                self.json(500, {"error": "local database unavailable"})

        def api(self, path, query):
            allowed = {
                "/api/status": set(),
                "/api/readings": {"kind", "limit"},
                "/api/stats": {"kind"},
                "/api/usb-snapshot": set(),
                "/api/usb-observations": {"limit"},
                "/api/export.csv": {"kind", "limit"},
            }
            if path not in allowed:
                self.json(404, {"error": "not found"})
                return
            params = parse_qs(query, keep_blank_values=True, strict_parsing=True)
            if set(params) - allowed[path] or any(len(v) != 1 for v in params.values()):
                raise ValueError("unknown or repeated query parameter")
            if path == "/api/usb-observations":
                self.json(200, store.usb_observations(limit=int(params.get("limit", ["500"])[0])))
                return
            kind = validate_kind(params.get("kind", ["live"])[0])
            limit = validate_limit(int(params.get("limit", ["500"])[0]))
            if path == "/api/status":
                self.json(200, {
                    "device": {"identity": "unknown", "connected": False,
                               "label_model": "FreeTec NC7004-675",
                               "acquisition_verified": False},
                    "collection": collection.status if collection else None,
                    "hardware_verified": False, "mode": "local-only",
                    "live_readings": store.stats(kind="live")["count"],
                    "demo_readings": store.stats(kind="demo")["count"],
                })
            elif path == "/api/readings":
                self.json(200, {"kind": kind, "readings": store.readings(kind=kind, limit=limit)})
            elif path == "/api/stats":
                self.json(200, store.stats(kind=kind))
            elif path == "/api/usb-snapshot":
                self.json(200, store.usb_snapshot())
            else:
                stream = io.StringIO(newline="")
                store.export_csv(stream, kind=kind, limit=limit if "limit" in params else None)
                self.send_bytes(200, stream.getvalue().encode("utf-8"), "text/csv; charset=utf-8")

        def do_POST(self):
            self.json(405, {"error": "read-only API"})

        do_PUT = do_POST
        do_PATCH = do_POST
        do_DELETE = do_POST
        do_OPTIONS = do_POST

    class LoopbackServer(ThreadingHTTPServer):
        def server_bind(self):
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                self.allow_reuse_address = False
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

    return LoopbackServer(("127.0.0.1", port), Handler)
