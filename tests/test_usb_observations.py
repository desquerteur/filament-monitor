import http.client
import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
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

    def batch(self, minutes, count, interval=1):
        for size, at in [(1, 0), (1 + count, minutes)]:
            data = bytearray(snapshot(82, [108] * size))
            data[1] = data[-31] = interval
            for i in range(size):
                data[67 + i * 4] = interval
            self.store.add_usb_snapshot(
                bytes(data), provenance="native_usb_capture",
                observed_at=(datetime.fromisoformat("2026-12-09T23:57:00+00:00")
                             + timedelta(minutes=at)).isoformat(),
            )
        return self.store.usb_observations()["observations"]

    def test_batch_uses_device_interval_across_midnight_without_changing_capture(self):
        rows = self.batch(15, 3, interval=5)
        self.assertEqual([r["estimated_at"] for r in rows], [
            "2026-12-09T23:59:30.000000+00:00", "2026-12-10T00:04:30.000000+00:00",
            "2026-12-10T00:09:30.000000+00:00"])
        self.assertTrue(all(r["recorded_at"] is None and r["estimate_basis"] == "device_interval"
                            and r["first_observed_at"] == "2026-12-10T00:12:00.000000+00:00"
                            for r in rows))
        self.assertEqual(self.store.usb_observations(limit=1)["observations"], rows[-1:])

    def test_late_read_tolerance_is_bounded_and_requires_continuity(self):
        from filament_monitor.storage import _estimate_batch

        def estimated(minutes, count=1440, gap=False):
            prior = [{"address": 0, "interval_seconds": 60}]
            batch = [{"address": 4*(i+1), "interval_seconds": 60} for i in range(count)]
            if gap:
                batch[-1]["address"] += 4
            start = datetime.fromisoformat("2026-01-01T10:00:00+00:00")
            _estimate_batch(prior, batch, start.isoformat(),
                            (start + timedelta(minutes=minutes)).isoformat(), 60)
            return sum("estimated_at" in row for row in batch)

        self.assertEqual(estimated(1442), 1440)
        self.assertEqual(estimated(1442.01), 0)
        self.assertEqual(estimated(1440, count=1439), 0)
        self.assertEqual(estimated(1439), 0)
        self.assertEqual(estimated(1441, gap=True), 0)

    def test_partial_interval_constrains_estimate_to_both_capture_edges(self):
        rows = self.batch(2.5, 3)
        self.assertEqual(rows[0]["estimated_at"], "2026-12-09T23:57:15.000000+00:00")
        self.assertEqual(rows[-1]["estimated_at"], "2026-12-09T23:59:15.000000+00:00")

    def test_discontinuous_or_changed_cadence_keeps_observation_only(self):
        self.assertFalse(any("estimated_at" in r for r in self.batch(12, 3)))
        data = bytearray(snapshot(82, [108] * 7))
        data[67 + 5 * 4] = 2
        self.store.add_usb_snapshot(bytes(data), observed_at="2026-12-10T00:12:00Z",
                                    provenance="native_usb_capture")
        self.assertFalse(any("estimated_at" in r for r in self.store.usb_observations()["observations"]))

    def test_realistic_three_page_reconnect_has_one_estimate_per_slot(self):
        before = snapshot(60, [108] * 29)
        after = snapshot(62, [108] * 17)
        full_page = snapshot(60, [108] * 64)[64:320]
        for data, at in [(before, "2026-01-02T10:00:00Z"),
                         (after[:64] + full_page * 2 + after[64:], "2026-01-02T11:55:40Z")]:
            self.store.add_usb_snapshot(data, observed_at=at, provenance="native_usb_capture")
        rows = self.store.usb_observations()["observations"]
        self.assertEqual(len(rows), 116)
        times = [datetime.fromisoformat(r["estimated_at"]) for r in rows]
        self.assertTrue(all(b - a == timedelta(minutes=1) for a, b in zip(times, times[1:])))
        self.assertEqual(sum("10:00:48" < t.strftime("%H:%M:%S") < "11:54:49" for t in times), 114)

    def test_full_day_reconnect_and_repeat_read(self):
        before = snapshot(67, [108] * 46)
        after = snapshot(90, [108] * 14)
        full_page = snapshot(67, [108] * 64)[64:320]
        catchup = after[:64] + full_page * 23 + after[64:]
        for data, at in [(before, "2026-01-02T10:00:00Z"),
                         (catchup, "2026-01-03T10:00:00Z"),
                         (after, "2026-01-03T10:00:02Z")]:
            self.store.add_usb_snapshot(data, observed_at=at, provenance="native_usb_capture")
        rows = self.store.usb_observations(limit=2000)["observations"]
        self.assertEqual(len(rows), 1440)
        self.assertEqual(len({r["address"] for r in rows}), 1440)
        times = [datetime.fromisoformat(r["estimated_at"]) for r in rows]
        self.assertEqual(times[0].isoformat(), "2026-01-02T10:00:30+00:00")
        self.assertEqual(times[-1].isoformat(), "2026-01-03T09:59:30+00:00")
        self.assertTrue(all(b - a == timedelta(minutes=1) for a, b in zip(times, times[1:])))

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
