import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from filament_monitor.server import make_server
from filament_monitor.storage import Store


def snapshot(page, temperatures):
    prefix = bytearray(32)
    prefix[:8] = bytes([255, 1, page, 255, 0, 255, 1, 5])
    prefix[8:16] = b"PRIVATE!"
    anchor = bytes([255] * 32)
    records = bytes(value for temp in temperatures for value in (2, temp, 40, 1))
    return bytes(prefix) + anchor + records.ljust(256, b"\xff") + bytes(prefix)


class UsbObservationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "data.sqlite3")

    def capture(self, second, temperatures, *, page=82, provenance="native_usb_capture"):
        self.store.add_usb_snapshot(
            snapshot(page, temperatures),
            observed_at=f"2026-12-09T16:30:{second:02d}Z",
            provenance=provenance,
        )

    def test_only_new_suffix_has_pc_observation_bounds(self):
        self.capture(0, [108])
        self.capture(1, [108])
        self.capture(2, [108, 110, 111])
        self.capture(3, [108, 110, 111])
        result = self.store.usb_observations()
        self.assertTrue(result["incomplete_history"])
        self.assertFalse(result["recorded_at_known"])
        self.assertEqual(result["inspected_capture_limit"], 2049)
        self.assertEqual(result["observations"], [
            {
                "address": 0x5204 + index * 4,
                "temperature_c": temperature,
                "humidity_rh": 40,
                "interval_seconds": 60,
                "recorded_at": None,
                "timestamp_basis": "pc_observed_new_record",
                "observed_after": "2026-12-09T16:30:01.000000+00:00",
                "first_observed_at": "2026-12-09T16:30:02.000000+00:00",
                "observed_before_or_at": "2026-12-09T16:30:02.000000+00:00",
            }
            for index, temperature in enumerate((22.2, 22.3))
        ])
        self.assertEqual(self.store.usb_observations(limit=1)["observations"],
                         result["observations"][-1:])
        self.assertNotIn("PRIVATE!", json.dumps(result))

    def test_page_changes_shrink_mutation_and_import_reset_baseline(self):
        self.capture(0, [108, 110], page=255)
        self.capture(1, [108, 110, 111], page=1)
        self.capture(2, [108, 110], page=1)
        self.capture(3, [107, 110, 111], page=1)
        self.capture(4, [107, 110, 111, 112], page=8)
        self.capture(5, [], page=8, provenance="operator_imported_capture")
        self.capture(6, [107, 110, 111, 112, 113], page=8)
        self.assertEqual(self.store.usb_observations()["observations"], [])
        self.capture(7, [107, 110, 111, 112, 113, 114], page=8)
        rows = self.store.usb_observations()["observations"]
        self.assertEqual([row["address"] for row in rows], [0x0814])

    def test_no_events_on_equal_or_reversed_capture_times(self):
        self.capture(0, [])
        self.capture(0, [110])
        self.capture(2, [110, 112])
        self.capture(1, [110, 112, 114])
        self.capture(3, [110, 112, 114, 116])
        self.assertEqual(self.store.usb_observations()["observations"], [])

    def test_route_is_read_only_validates_queries_and_returns_empty_history(self):
        server = make_server(self.store, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def request(query="", method="GET"):
            connection = http.client.HTTPConnection(*server.server_address, timeout=3)
            try:
                connection.request(method, "/api/usb-observations" + query)
                response = connection.getresponse()
                return response.status, json.loads(response.read())
            finally:
                connection.close()

        status, body = request("?limit=2000")
        self.assertEqual((status, body.get("observations")), (200, []))
        for query in ("?limit=0", "?limit=2001", "?limit=", "?limit=2&limit=3", "?kind=live"):
            with self.subTest(query=query):
                self.assertEqual(request(query)[0], 400)
        self.assertEqual(request(method="POST")[0], 405)
