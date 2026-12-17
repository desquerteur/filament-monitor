"""Real loopback requests against a disposable store, never a USB reader."""
from contextlib import closing
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest

from filament_monitor.desktop import Poller
from filament_monitor.server import make_server
from filament_monitor.storage import Store


class CsvHttpTests(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "test.sqlite3"
        self.store = Store(path)
        self.server = self.enterContext(make_server(self.store, port=0, collection=Poller()))
        self.thread = threading.Thread(target=self.server.serve_forever, args=(.03,))
        self.thread.start()
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.shutdown)
        host, port = self.server.server_address
        token = json.loads(self.request("/api/status")[1])["clear_token"]
        self.headers = {"Content-Type": "application/octet-stream", "Origin": f"http://{host}:{port}",
                        "X-FreeTec-Token": token}
        self.file = (b"timestamp,temperature_c,humidity_pct,source,kind\r\n"
                     b"2026-03-20T08:00:00Z,-3.5,35.9,fixture,demo\r\n")

    def request(self, path, body=None, **options):
        with closing(http.client.HTTPConnection(*self.server.server_address, timeout=5)) as client:
            client.request("GET" if body is None else "POST", path, body,
                           headers={} if body is None else {**self.headers, **options})
            response = client.getresponse()
            return response.status, response.read()

    def preview(self, body, **headers):
        code, result = self.request("/api/csv/preview", body, **headers)
        self.assertEqual(code, 200, result)
        return json.loads(result)

    def commit(self, body, preview, **headers):
        return self.request("/api/csv/import", body, **{"X-CSV-Preview": preview["digest"], **headers})

    def test_preview_binding_permissions_and_demo(self):
        for key in ("Origin", "X-FreeTec-Token", "Content-Type"):
            self.assertEqual(self.request("/api/csv/preview", self.file, **{key: "wrong"})[0], 403)
        self.assertEqual(self.request("/api/csv/preview", self.file, **{"X-FreeTec-Bridge": "1"})[0], 405)
        self.assertEqual(self.request("/api/csv/import", self.file)[0], 409)
        preview = self.preview(self.file)
        self.assertEqual(self.store.count("demo"), 0)
        self.assertEqual(self.commit(self.file.replace(b"35.9", b"16.2"), preview)[0], 409)
        self.assertEqual(self.store.count("demo"), 0)
        self.assertEqual(self.commit(self.file, preview)[0], 200)
        self.assertEqual(self.commit(self.file, preview)[0], 409)
        self.assertEqual(self.store.count("demo"), 1)
        self.assertEqual(self.store.count("live"), 0)
        german = self.request("/api/export.csv?kind=demo&excel=de")[1]
        self.assertTrue(german.startswith(b"\xef\xbb\xbf"))
        self.assertIn(b";-3,5;35,9;fixture;demo", german)
        self.assertEqual(self.preview(german)["duplicates"], 1)
        data = json.loads(self.request("/api/csv-window?kind=demo")[1])
        self.assertEqual((data["count"], data["mean_t"], data["mean_h"]), (1, -3.5, 35.9))
        self.assertEqual(len(data["points"]), 1)
        self.assertEqual(json.loads(self.request("/api/csv-window")[1])["count"], 0)

    def test_usb_export_round_trip_both_variants(self):
        with closing(self.store.connect()) as db, db:
            db.executemany("INSERT INTO usb_plot VALUES (?,?,?,?,?,?,?,?,?)",
                           ((i*1000000, i, 256, 21.3, 45, 60, 0, i*1000000+1000, i % 2)
                            for i in range(1, 3001)))
        path = "/api/usb.csv?start=0&end=3000000"
        german = self.request(path + "&excel=de")[1]
        self.assertTrue(german.startswith(b"\xef\xbb\xbf"))
        self.assertIn(b";256;21,3;45;60", german)
        self.assertEqual(self.request(path + "&excel=bad")[0], 400)
        preview = self.preview(german)
        self.assertEqual(preview["added"], 3000)
        self.assertEqual(self.commit(german, preview)[0], 200)
        plain = self.request(path)[1]
        self.assertIn(b",256,21.3,45,60", plain)
        self.assertEqual(self.preview(plain)["duplicates"], 3000)
        self.assertEqual(self.store.count("live"), 3000)
        self.assertEqual(self.request(path + "&excel=de")[1], german)
        chart = json.loads(self.request("/api/csv-window?kind=live")[1])
        self.assertEqual(chart["count"], 3000)
        self.assertLessEqual(len(chart["points"]), 2880)
        self.assertAlmostEqual(chart["mean_t"], 21.3)
        part = json.loads(self.request("/api/csv-window?kind=live&start=0&end=3500")[1])
        self.assertEqual(part["count"], 3)

    def test_vendor_preview_and_rollback(self):
        payload = ("Nummer\tAufzeichnungszeit\tTemperatur(°C)\tLuftfeuchtigkeit(%)\r\n"
                   "1\t2026-12-03 14:32:00\t22,2\t37,5\r\n")
        headers = {"X-CSV-Offset": "+01:00"}
        data = payload.encode("utf-16")
        preview = self.preview(data, **headers)
        self.assertEqual(preview["format"], "vendor")
        self.assertIn("13:32:00", preview["first"])
        self.assertEqual(self.commit(data, preview)[0], 409)
        self.assertEqual(self.commit(data, preview, **headers)[0], 200)
        bad = (payload + "2\t2026-12-03 14:33:00\t19\t101\r\n").encode("utf-16")
        self.assertEqual(self.request("/api/csv/preview", bad, **headers)[0], 400)
        self.assertEqual(self.store.count("live"), 1)
