import base64
import http.client
import io
import socket
import ssl
import threading
import unittest
from unittest.mock import patch

from filament_monitor import lan_bridge as bridge


HOST = "192.168.178.123"
NETWORK = "192.168.178.0/24"
PASSWORD = "synthetic-bridge-test-password"
AUTH = base64.b64encode(f"monitor:{PASSWORD}".encode("ascii")).decode("ascii")


class BridgeTests(unittest.TestCase):
    def exchange(self, target="/", *, host=f"{HOST}:8767", peer="192.168.178.50",
                 auth=f"Basic {AUTH}", method="GET", extra=""):
        headers = f"Host: {host}\r\n" if host is not None else ""
        if auth is not None:
            headers += f"Authorization: {auth}\r\n"
        request = f"{method} {target} HTTP/1.1\r\n{headers}{extra}\r\n".encode("ascii")
        handler = bridge.make_handler(bridge.LanProfile.from_values(HOST, NETWORK, 8767), PASSWORD)

        def handle(server):
            with server:
                handler(server, (peer, 12345), None)

        left, right = socket.socketpair()
        with left:
            left.settimeout(4)
            worker = threading.Thread(target=handle, args=(right,))
            worker.start()
            try:
                left.sendall(request)
                response = http.client.HTTPResponse(left, method=method)
                with response:
                    response.begin()
                    return response.status, response.headers, response.read()
            finally:
                worker.join(timeout=4)

    @patch.object(bridge.http.client, "HTTPConnection")
    def test_denies_invalid_peer_and_host_before_proxying(self, upstream):
        for peer in ("192.168.179.50", "127.0.0.1", "192.168.178.0", "192.168.178.255", "::1"):
            with self.subTest(peer=peer):
                self.assertEqual(self.exchange(peer=peer)[0], 403)
        for host in (None, HOST, "evil.local:8767", f"{HOST}:8766"):
            with self.subTest(host=host):
                self.assertEqual(self.exchange(host=host)[0], 403)
        self.assertEqual(self.exchange(extra=f"Host: {HOST}:8767\r\n")[0], 403)
        upstream.assert_not_called()

    @patch.object(bridge.http.client, "HTTPConnection")
    def test_challenges_without_exposing_content(self, upstream):
        for auth in (None, "Basic broken?", "Bearer token", f"Basic {base64.b64encode(b'wrong:secret').decode()}"):
            with self.subTest(auth=auth):
                status, headers, body = self.exchange("/api/readings", auth=auth)
                self.assertEqual(status, 401)
                self.assertEqual(headers["WWW-Authenticate"], 'Basic realm="FilamentMonitorWiFi"')
                self.assertNotIn(PASSWORD.encode(), body)
        self.assertEqual(self.exchange(extra=f"Authorization: Basic {AUTH}\r\n")[0], 401)
        self.assertEqual(self.exchange("/not-allowed", auth=None)[0], 401)
        upstream.assert_not_called()

    @patch.object(bridge.http.client, "HTTPConnection")
    def test_rejects_unlisted_paths_and_non_get_methods(self, upstream):
        for target in ("https://example.test/", "//example.test/", "//api/status",
                       "/api/../api/status", "/api/%73tatus", "/api\\status",
                       "/api/status#fragment", "/api/control", "/favicon.ico",
                       "/api/readings?kind=%z0", "/api/readings?kind=demo\\"):
            with self.subTest(target=target):
                self.assertIn(self.exchange(target)[0], (400, 404))
        for method in ("HEAD", "POST", "PUT", "DELETE", "OPTIONS", "CONNECT", "TRACE"):
            with self.subTest(method=method):
                status, headers, body = self.exchange(method=method)
                self.assertEqual(status, 405)
                self.assertEqual(headers["Allow"], "GET")
                if method == "HEAD":
                    self.assertEqual(body, b"")
        self.assertEqual(self.exchange(extra="Content-Length: 1\r\n")[0], 400)
        self.assertEqual(self.exchange(extra="Transfer-Encoding: chunked\r\n")[0], 400)
        upstream.assert_not_called()

    @patch.object(bridge.http.client, "HTTPConnection")
    def test_proxies_only_fixed_target_and_headers(self, upstream):
        conn = upstream.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.length = 2
        response.getheader.return_value = None
        response.read.return_value = b"{}"
        target = "/api/readings?kind=l%69ve&limit=2"
        status, headers, body = self.exchange(
            target, extra="Cookie: secret=yes\r\nX-Forwarded-Host: example.test\r\n")
        self.assertEqual((status, body), (200, b"{}"))
        upstream.assert_called_once_with("127.0.0.1", 8766, timeout=3)
        conn.request.assert_called_once_with("GET", target, headers={"Host": "127.0.0.1:8766"})
        conn.close.assert_called_once_with()
        self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertNotIn("Set-Cookie", headers)

    @patch.object(bridge.http.client, "HTTPConnection")
    def test_upstream_errors_are_generic(self, upstream):
        conn = upstream.return_value
        conn.request.side_effect = OSError("private upstream error")
        status, _, body = self.exchange()
        self.assertEqual(status, 502)
        self.assertNotIn(b"private upstream error", body)
        conn.close.assert_called_once()

    @patch.object(bridge.http.client, "HTTPConnection")
    def test_rejects_oversized_and_truncated_upstream_responses(self, upstream):
        response = upstream.return_value.getresponse.return_value
        response.status = 200
        response.getheader.return_value = None
        response.length = bridge.MAX_RESPONSE_BYTES + 1
        self.assertEqual(self.exchange()[0], 502)
        response.read.assert_not_called()
        response.length = None
        response.read.side_effect = io.BytesIO(b"x" * (bridge.MAX_RESPONSE_BYTES + 1)).read
        self.assertEqual(self.exchange()[0], 502)
        response.read.assert_called_once_with(bridge.MAX_RESPONSE_BYTES + 1)
        response.length = 10
        response.read.side_effect = None
        response.read.return_value = b"short"
        self.assertEqual(self.exchange()[0], 502)

    @patch.object(bridge.ssl, "SSLContext")
    def test_tls_context_loads_explicit_identity_and_requires_tls_1_2(self, factory):
        context = bridge.make_tls_context("certificate.pem", "key.pem")
        factory.assert_called_once_with(ssl.PROTOCOL_TLS_SERVER)
        self.assertEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)
        context.load_cert_chain.assert_called_once_with("certificate.pem", "key.pem", password="")

    def test_profile_requires_explicit_private_ipv4_and_subnet(self):
        profile = bridge.LanProfile.from_values(HOST, NETWORK, 8767)
        self.assertEqual(profile.authority, f"{HOST}:8767")
        for host, network in (
            ("0.0.0.0", NETWORK), ("127.0.0.1", "127.0.0.0/8"), ("::1", "::/128"),
            ("169.254.1.1", "169.254.0.0/16"), ("224.0.0.1", "224.0.0.0/24"),
            ("100.64.0.2", "100.64.0.0/10"), ("192.0.2.1", "192.0.2.0/24"),
            (HOST, "192.168.179.0/24"), (HOST, "0.0.0.0/0"),
            ("192.168.178.0", NETWORK), ("192.168.178.255", NETWORK),
            (HOST, "192.168.178.1/24"), (HOST, "192.168.178.0"),
        ):
            with self.subTest(host=host, network=network), self.assertRaises(ValueError):
                bridge.LanProfile.from_values(host, network, 8767)
        for port in (0, 65536):
            with self.subTest(port=port), self.assertRaises(ValueError):
                bridge.LanProfile.from_values(HOST, NETWORK, port)

    def test_rejects_missing_or_short_password(self):
        profile = bridge.LanProfile.from_values(HOST, NETWORK, 8767)
        for password in ("", "a" * 23, "a" * 24 + "\n"):
            with self.subTest(length=len(password)), self.assertRaises(ValueError):
                bridge.make_handler(profile, password)


if __name__ == "__main__":
    unittest.main()

