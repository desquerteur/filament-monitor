import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from filament_monitor.server import make_server
from filament_monitor.storage import Store

class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        web = self.root / "web"
        web.mkdir()
        (web / "index.html").write_text("<h1>Monitor</h1>", encoding="utf-8")
        (self.root / "secret.txt").write_text("private", encoding="utf-8")
        self.store = Store(self.root / "data.sqlite3")
        self.store.add(timestamp="2026-12-09T12:00:00Z", temperature_c=22,
                       humidity_pct=45, source="fixture", kind="demo")
        self.server = make_server(self.store, host="127.0.0.1", port=0, web_root=web)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close_server)

    def close_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, path, method="GET", headers=None):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        try:
            connection.request(method, path, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.read(), dict(response.getheaders())
        finally:
            connection.close()

    def test_usb_csv_has_all_original_points_and_distinct_times(self):
        from contextlib import closing
        with closing(self.store.connect()) as db, db:
            db.executemany("INSERT INTO usb_plot VALUES (?,?,?,?,?,?,?,?,?)",
                           ((i*1000, i, 256, 21.3, 45, 60, 0, 4000000, i % 2) for i in range(3000)))
        code, data, headers = self.request("/api/usb.csv?start=1&end=2999")
        self.assertEqual(code, 200)
        self.assertEqual(int(headers["Content-Length"]), len(data))
        lines = data.decode().splitlines()
        self.assertEqual(len(lines), 3000)
        self.assertTrue(lines[1].startswith("1970-01-01T00:00:00.001000+00:00,"))
        self.assertEqual(lines[2], ",1970-01-01T00:00:04.000000+00:00,256,21.3,45,60")
        for params in ("", "start=1&end=0", "start=0&end=99999999999", "start=1&end=2&end=3"):
            self.assertEqual(self.request("/api/usb.csv?" + params)[0], 400)

    def test_status_never_claims_verified_hardware(self):
        code, body, _ = self.request("/api/status")
        status = json.loads(body)
        self.assertEqual(code, 200)
        self.assertFalse(status["hardware_verified"])
        self.assertFalse(status["device"]["connected"])
        self.assertEqual(status["device"]["identity"], "unknown")
        self.assertEqual(status["live_readings"], 0)
        self.assertEqual(status["demo_readings"], 1)

    def test_readings_stats_export_and_empty_live(self):
        self.assertEqual(json.loads(self.request("/api/readings")[1])["readings"], [])
        rows = json.loads(self.request("/api/readings?kind=demo")[1])
        self.assertEqual(rows["readings"][0]["temperature_c"], 22)
        self.assertEqual(json.loads(self.request("/api/stats?kind=demo")[1])["count"], 1)
        code, body, headers = self.request("/api/export.csv?kind=demo")
        self.assertEqual(code, 200)
        self.assertIn(b"fixture,demo", body)
        self.assertIn("text/csv", headers["Content-Type"])

    def test_static_and_traversal(self):
        self.assertEqual(self.request("/")[1], b"<h1>Monitor</h1>")
        for path in ["/../secret.txt", "/%2e%2e/secret.txt", "/..%5csecret.txt",
                     "/%00", "/api/missing", "/missing"]:
            with self.subTest(path=path):
                code, body, _ = self.request(path)
                self.assertIn(code, [400, 404])
                self.assertNotIn(b"private", body)

    def test_rejects_invalid_query_and_writes(self):
        for query in ["limit=0", "limit=10001", "limit=no", "kind=all",
                      "kind=live&kind=demo", "unknown=yes", "limit="]:
            with self.subTest(query=query):
                self.assertEqual(self.request("/api/readings?" + query)[0], 400)
        self.assertEqual(self.request("/api/readings", method="POST")[0], 405)

    def test_rejects_nonlocal_host_headers(self):
        self.assertEqual(self.request("/api/status", headers={"Host": "evil.example"})[0], 403)

    def test_rejects_lan_bind(self):
        with self.assertRaises(ValueError):
            make_server(self.store, host="0.0.0.0", port=0)
        with self.assertRaises(ValueError):
            make_server(self.store, host="192.168.1.1", port=0)

    def test_status_distinguishes_label_from_acquisition(self):
        status = json.loads(self.request("/api/status")[1])
        self.assertEqual(status["device"]["label_model"], "FreeTec NC7004-675")
        self.assertFalse(status["device"]["acquisition_verified"])

    def test_csv_export_defaults_to_all_rows_not_readings_page_size(self):
        import io
        fixture = ("timestamp,temperature_c,humidity_pct,source\n"
                   + "2026-12-09T12:00:00Z,20,40,many\n" * 501)
        self.store.import_csv(io.StringIO(fixture), kind="live")
        code, body, _ = self.request("/api/export.csv")
        self.assertEqual(code, 200)
        self.assertEqual(len(body.splitlines()), 502)
        self.assertEqual(len(self.request("/api/export.csv?limit=1")[1].splitlines()), 2)
