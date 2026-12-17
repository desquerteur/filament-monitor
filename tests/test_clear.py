"""Regression cases for desktop-only clear and offline boundary persistence."""
import http.client
import json
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from filament_monitor.desktop import Poller
from filament_monitor.server import make_server
from filament_monitor.storage import Store
from test_usb_observations import snapshot


class ClearTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "measurements.sqlite3")

    def add(self, second, payload, provenance="native_usb_capture"):
        return self.store.add_usb_snapshot(
            payload, observed_at=f"2026-01-01T10:00:{second:02d}Z", provenance=provenance)

    def test_cursor_survives_repeat_delete_restart_and_page_change(self):
        self.add(0, snapshot(2, [100, 101]))
        self.assertEqual(self.store.clear_usb(), 1)
        self.assertEqual(self.store.clear_usb(), 0)
        self.store = Store(self.store.path)
        self.assertEqual(self.store.usb_resume_page(), 2)
        self.assertEqual(self.add(1, snapshot(2, [100, 101])), 0)
        self.assertEqual(self.add(2, snapshot(2, [100, 101, 102])), 1)
        self.assertEqual(self.store.usb_observations()["observations"][0]["address"], 520)
        self.store.clear_usb()
        payload = snapshot(3, [113])
        payload = payload[:64] + snapshot(2, list(range(100, 164)))[64:320] + payload[64:]
        self.add(3, payload)
        self.assertEqual(self.store.usb_resume_page(), 3)
        rows = self.store.usb_observations()["observations"]
        self.assertEqual([r["address"] for r in rows], list(range(524, 769, 4)))
        self.assertEqual(self.add(4, snapshot(3, [113])), 1)
        self.assertEqual(self.store.usb_observations()["observations"], rows)

    def test_physical_hold_rejects_stale_pages_imports_and_full_indicator(self):
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT INTO usb_reset VALUES (1,150,5,1)")
            db.execute("INSERT INTO usb_boundary VALUES (1,'2026-01-01T09:00:00.000000+00:00')")
        self.store.clear_usb()
        for page in [150, 151, 1]:
            with self.assertRaises(ValueError):
                self.add(1, snapshot(page, [100]))
        first = bytearray(snapshot(1, [103, 105, 107]))
        first[3] = first[-29] = 1
        with self.assertRaises(ValueError):
            self.add(2, bytes(first), "operator_imported_capture")
        self.assertTrue(self.store.awaiting_reset())
        self.assertIsNone(self.store.usb_snapshot()["snapshot"])
        self.assertEqual(self.add(3, bytes(first)), 3)
        self.assertFalse(self.store.awaiting_reset())
        self.assertEqual(len(self.store.usb_observations()["observations"]), 3)

    def test_clear_requires_same_origin_single_use_token_and_json(self):
        self.add(0, snapshot(2, [100]))
        poller = Poller()
        class Options:
            status = {"state": "current"}

            def request_install(self):
                self.status = {"state": "searching"}
                return True

            def set_enabled(self, value):
                self.status = {"state": "checking" if value else "off"}

        with make_server(self.store, port=0, collection=poller, updates=Options()) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            host, port = server.server_address
            origin = f"http://{host}:{port}"

            def request(headers, body=None, path="/api/clear-usb"):
                with closing(http.client.HTTPConnection(host, port, timeout=4)) as conn:
                    conn.request("GET" if body is None else "POST",
                                 "/api/status" if body is None else path,
                                 body=body, headers=headers)
                    reply = conn.getresponse()
                    return reply.status, json.loads(reply.read())
            try:
                self.assertNotIn("clear_token", request({"X-FreeTec-Bridge": "1"})[1])
                token = request({})[1]["clear_token"]
                headers = {"Origin": origin, "Content-Type": "application/json",
                           "X-FreeTec-Token": token}
                self.assertNotIn("updates", request({"X-FreeTec-Bridge": "1"})[1])
                identity = {"X-FreeTec-Window": poller.window_id}
                for invalid in ({}, {"X-FreeTec-Window": "wrong"}, {**identity, "X-FreeTec-Bridge": "1"}):
                    self.assertNotIn("window_claimed", request(invalid)[1])
                    self.assertFalse(poller.window_seen.is_set())
                self.assertFalse(request(identity)[1]["window_claimed"])
                self.assertTrue(poller.window_seen.is_set())
                poller.window_claimed.set()
                self.assertTrue(request(identity)[1]["window_claimed"])
                log = self.store.path.parent / "diagnostics.log"
                action = json.dumps({"action": "open"})
                endpoint = "/api/diagnostics/open"
                with patch("filament_monitor.server.subprocess.Popen") as launch, \
                        patch.dict("os.environ", {"SystemRoot": "Windows"}):
                    self.assertEqual(request(headers, action, endpoint)[0], 503)
                    log.write_text("test data")
                    for key in ("Origin", "X-FreeTec-Token"):
                        self.assertEqual(request({**headers, key: "wrong"}, action, endpoint)[0], 403)
                    self.assertEqual(request({**headers, "X-FreeTec-Bridge": "1"}, action, endpoint)[0], 405)
                    self.assertEqual(request(headers, '{"action":"open","path":"other"}', endpoint)[0], 400)
                    launch.assert_not_called()
                    self.assertEqual(request(headers, action, endpoint), (202, {"opened": True}))
                    launch.assert_called_once_with([Path("Windows/System32/notepad.exe"), log], shell=False)
                install = "/api/updates/install"
                start = json.dumps({"action": "install"})
                self.assertEqual(request({**headers, "X-FreeTec-Bridge": "1"}, start, install)[0], 405)
                self.assertEqual(request({**headers, "Origin": "https://example.org"}, start, install)[0], 403)
                self.assertEqual(request({**headers, "X-FreeTec-Token": "invalid"}, start, install)[0], 403)
                self.assertEqual(request(headers, "{}", install)[0], 400)
                self.assertEqual(request(headers, start, install), (202, {"state": "searching"}))
                option = "/api/updates/off"
                disable = json.dumps({"updates": "off"})
                self.assertEqual(request({**headers, "X-FreeTec-Bridge": "1"}, disable, option)[0], 405)
                self.assertEqual(request({**headers, "Origin": "https://example.org"}, disable, option)[0], 403)
                self.assertEqual(request({**headers, "X-FreeTec-Token": "invalid"}, disable, option)[0], 403)
                self.assertEqual(request(headers, "{}", option)[0], 400)
                self.assertEqual(request(headers, disable, option), (200, {"state": "off"}))
                body = json.dumps({"confirm": "CLEAR USB HISTORY"})
                retry = json.dumps({"action": "retry"})
                path = "/api/retry-usb"
                self.assertEqual(request(headers, body, path)[0], 400)
                self.assertEqual(request({**headers, "X-FreeTec-Bridge": "1"}, retry, path)[0], 405)
                self.assertEqual(request({**headers, "X-FreeTec-Token": "invalid"}, retry, path)[0], 403)
                self.assertFalse(poller.wake.is_set())
                self.assertEqual(request(headers, retry, path)[0], 202)
                self.assertTrue(poller.wake.is_set())
                for key in (*headers, "Host"):
                    self.assertEqual(request({**headers, key: "invalid"}, body)[0], 403)
                self.assertEqual(request(headers, "{}")[0], 400)
                self.assertIsNotNone(self.store.usb_snapshot()["snapshot"])
                self.assertEqual(request(headers, body), (200, {"cleared": 1, "device_erased": False}))
                self.assertEqual(request(headers, body)[0], 403)
                self.assertIsNone(self.store.usb_snapshot()["snapshot"])
            finally:
                server.shutdown()
                thread.join()
