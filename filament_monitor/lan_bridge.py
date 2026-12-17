"""Opt-in TLS bridge for the read-only dashboard on an explicit private IPv4 subnet."""

import argparse
import base64
import binascii
from dataclasses import dataclass
import hashlib
import hmac
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import os
import re
import ssl
import threading


_PRIVATE_NETWORKS = tuple(ipaddress.IPv4Network(cidr) for cidr in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
))
_JSON = "application/json; charset=utf-8"
_CONTENT_TYPES = {
    "/": "text/html; charset=utf-8",
    "/styles.css": "text/css; charset=utf-8",
    "/logo.svg": "image/svg+xml",
    "/thermometer-red.ico": "image/x-icon",
    "/language.js": "text/javascript; charset=utf-8",
    "/diagnostics.js": "text/javascript; charset=utf-8",
    "/app.js": "text/javascript; charset=utf-8",
    "/api/status": _JSON,
    "/api/usb-snapshot": _JSON,
    "/api/usb-window": _JSON,
    "/api/usb-observations": _JSON,
    "/api/readings": _JSON,
    "/api/stats": _JSON,
    "/api/export.csv": "text/csv; charset=utf-8",
}
_QUERY = re.compile(r"(?:[a-zA-Z0-9._~!$&'()*+,;=:@/?-]|%[0-9a-fA-F]{2})*")
_CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
_UPSTREAM_HOST, _UPSTREAM_PORT = "127.0.0.1", 8766
MAX_RESPONSE_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class LanProfile:
    """The one accepted IP authority and the permitted peer subnet."""

    host: ipaddress.IPv4Address
    network: ipaddress.IPv4Network
    port: int

    def __post_init__(self):
        if not any(self.network.subnet_of(private) for private in _PRIVATE_NETWORKS):
            raise ValueError("--network must be wholly within an RFC 1918 IPv4 range")
        if not self.permits_peer(str(self.host)):
            raise ValueError("--host must be a usable IPv4 address in --network")
        if not 1 <= self.port <= 65535:
            raise ValueError("--port must be between 1 and 65535")

    @classmethod
    def from_values(cls, host: str, network: str, port: int) -> "LanProfile":
        if not re.fullmatch(r"[0-9.]+/[0-9]{1,2}", network):
            raise ValueError("--network must be an IPv4 CIDR")
        try:
            address = ipaddress.IPv4Address(host)
            subnet = ipaddress.IPv4Network(network)
        except ValueError:
            raise ValueError("--host and --network must be a valid IPv4 address and CIDR") from None
        return cls(address, subnet, port)

    @property
    def authority(self) -> str:
        return f"{self.host}:{self.port}"

    def permits_peer(self, address: str) -> bool:
        try:
            peer = ipaddress.IPv4Address(address)
        except ValueError:
            return False
        return peer in self.network and (
            self.network.prefixlen >= 31
            or peer not in (self.network.network_address, self.network.broadcast_address)
        )


def _password_digest(password: str) -> bytes:
    if len(password) < 24 or any(not 32 <= ord(ch) <= 126 for ch in password):
        raise ValueError("FILAMENT_LAN_PASSWORD must have at least 24 printable ASCII characters")
    return hashlib.sha256(f"monitor:{password}".encode("ascii")).digest()


def _authenticated(values: list[str], expected: bytes) -> bool:
    if len(values) != 1:
        return False
    scheme, _, credential = values[0].partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        supplied = base64.b64decode(credential, validate=True)
    except (ValueError, binascii.Error):
        return False
    return hmac.compare_digest(hashlib.sha256(supplied).digest(), expected)


def _fetch(target: str) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection(_UPSTREAM_HOST, _UPSTREAM_PORT, timeout=3)
    try:
        headers = {"Host": f"{_UPSTREAM_HOST}:{_UPSTREAM_PORT}"}
        if target.partition("?")[0] == "/api/status":
            headers["X-FreeTec-Bridge"] = "1"
        conn.request("GET", target, headers=headers)
        response = conn.getresponse()
        if response.status in (400, 404):
            return response.status, b""
        if response.status != 200 or response.getheader("Content-Encoding") not in (None, "identity"):
            return 502, b""
        expected = response.length
        if expected is not None and expected > MAX_RESPONSE_BYTES:
            return 502, b""
        payload = response.read(MAX_RESPONSE_BYTES + 1)
        if len(payload) > MAX_RESPONSE_BYTES or (expected is not None and len(payload) != expected):
            return 502, b""
        return 200, payload
    except (OSError, http.client.HTTPException, ValueError):
        return 502, b""
    finally:
        conn.close()


def make_handler(profile: LanProfile, password: str) -> type[BaseHTTPRequestHandler]:
    """Build the HTTP handler; the production listener wraps every connection in TLS."""
    expected = _password_digest(password)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def send_bytes(self, status, data, content_type, headers=()):
            self.send_response_only(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", _CSP)
            self.send_header("Referrer-Policy", "no-referrer")
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def send_error(self, code, message=None, explain=None):
            # Neither client input nor upstream messages belong in errors.
            self.close_connection = True
            if self.request_version == "HTTP/0.9":
                self.request_version = "HTTP/1.0"
            self.send_bytes(code, b"Request rejected.\n", "text/plain; charset=utf-8")

        def parse_request(self):
            if not super().parse_request():
                return False
            self.close_connection = True
            if self.request_version not in {"HTTP/1.0", "HTTP/1.1"} or self.headers.defects:
                self.send_error(400)
                return False
            if (not profile.permits_peer(self.client_address[0])
                    or self.headers.get_all("Host") != [profile.authority]):
                self.send_error(403)
                return False
            if not _authenticated(self.headers.get_all("Authorization", []), expected):
                self.send_bytes(401, b"Authentication required.\n", "text/plain; charset=utf-8",
                                (("WWW-Authenticate", 'Basic realm="Temperatursensor"'),))
                return False
            if self.command != "GET":
                self.send_bytes(405, b"Only GET is allowed.\n", "text/plain; charset=utf-8",
                                (("Allow", "GET"),))
                return False
            if (self.headers.get_all("Content-Length") not in (None, ["0"])
                    or "Transfer-Encoding" in self.headers or "Expect" in self.headers):
                self.send_error(400)
                return False
            return True

        def do_GET(self):
            # http.server normalizes leading slashes in self.path; validate the original.
            target = self.requestline.split()[1]
            path, _, query = target.partition("?")
            if path not in _CONTENT_TYPES:
                self.send_error(404)
                return
            if len(query) > 4096 or not _QUERY.fullmatch(query):
                self.send_error(400)
                return
            status, data = _fetch(target)
            if status == 200:
                self.send_bytes(status, data, _CONTENT_TYPES[path])
            elif status == 502:
                self.send_bytes(502, b"Local dashboard unavailable.\n", "text/plain; charset=utf-8")
            else:
                self.send_error(status)

    return Handler


def make_tls_context(cert: str, key: str) -> ssl.SSLContext:
    """Load a caller-provisioned certificate and key without a password prompt."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key, password="")
    return context


class _TlsServer(ThreadingHTTPServer):
    def __init__(self, profile: LanProfile, handler: type[BaseHTTPRequestHandler],
                 context: ssl.SSLContext):
        self._profile = profile
        self._context = context
        self._workers = threading.BoundedSemaphore(16)
        super().__init__((str(profile.host), profile.port), handler)

    def verify_request(self, request, client_address):
        return self._profile.permits_peer(client_address[0])

    def process_request(self, request, client_address):
        if not self._workers.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._workers.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._workers.release()

    def finish_request(self, request, client_address):
        # TLS negotiation belongs in the worker, not in the accept loop.
        request.settimeout(5)
        with self._context.wrap_socket(request, server_side=True) as secure:
            super().finish_request(secure, client_address)

    def handle_error(self, request, client_address):
        # Do not log request data, TLS failures, or credentials.
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="private IPv4 address to bind")
    parser.add_argument("--network", required=True, help="permitted RFC 1918 IPv4 CIDR")
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--cert", required=True, help="PEM certificate")
    parser.add_argument("--key", required=True, help="PEM private key")
    args = parser.parse_args()
    try:
        profile = LanProfile.from_values(args.host, args.network, args.port)
        handler = make_handler(profile, os.environ.get("FILAMENT_LAN_PASSWORD", ""))
    except ValueError as exc:
        parser.error(str(exc))
    try:
        context = make_tls_context(args.cert, args.key)
        server = _TlsServer(profile, handler, context)
    except (OSError, ValueError):
        parser.exit(1, "Could not load the TLS identity or bind the private address.\n")
    with server:
        print(f"Private dashboard listening at https://{profile.authority}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
