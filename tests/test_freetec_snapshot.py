import unittest
from filament_monitor.freetec import inspect_latest_snapshot


class LatestSnapshotTests(unittest.TestCase):
    def test_native_forward_pages_preserve_addresses_and_unknown_times(self):
        from filament_monitor.freetec import inspect_native_snapshot
        last = self.fixture()
        full = last[64:68] * 64
        payload = last[:64] + full * 2 + last[64:]
        pages = inspect_native_snapshot(payload)
        self.assertEqual([len(page.records) for page in pages], [64, 64, 2])
        self.assertEqual([page.records[0].address for page in pages], [0x5000, 0x5100, 0x5200])
        self.assertEqual(pages[-1], inspect_latest_snapshot(last))
        self.assertTrue(all(not page.measurement_timestamps_verified for page in pages))
        with self.assertRaises(ValueError):
            inspect_latest_snapshot(payload)

    def test_native_rejects_missing_slots_invalid_lengths_and_underflow(self):
        from filament_monitor.freetec import inspect_native_snapshot
        last = self.fixture()
        full = last[64:68] * 64
        for middle in (full[:-1], full + b"x", full * 82, last[64:320], full[:-4] + b"\xff" * 4):
            with self.subTest(length=len(middle)), self.assertRaises(ValueError):
                inspect_native_snapshot(last[:64] + middle + last[64:])

    def fixture(self):
        prefix = bytearray(32)
        prefix[:8] = bytes([255, 1, 82, 255, 0, 255, 1, 5])
        prefix[8:16] = b"PRIVATE!"
        anchor = bytearray(32)
        anchor[:8] = bytes([1, 0, 26, 12, 9, 14, 30, 0])
        page = bytearray([255] * 256)
        page[:8] = bytes([2, 108, 40, 1, 2, 110, 39, 1])
        return bytes(prefix + anchor + page + prefix)

    def test_decodes_records_without_inventing_sample_timestamps(self):
        result = inspect_latest_snapshot(self.fixture())
        self.assertEqual(len(result.records), 2)
        self.assertEqual(result.records[-1].temperature_c, 22.2)
        self.assertEqual(result.records[-1].address, 0x5204)
        self.assertEqual(result.logger_start_local, "2026-12-09T14:30:00")
        self.assertFalse(result.measurement_timestamps_verified)
        self.assertNotIn("PRIVATE", repr(result))
        self.assertFalse(hasattr(result.records[-1], "timestamp"))

    def test_rejects_bad_size_or_changed_state(self):
        for data in [self.fixture()[:-1], self.fixture() + b"x"]:
            with self.assertRaises(ValueError):
                inspect_latest_snapshot(data)
        data = bytearray(self.fixture())
        data[322] = 83
        with self.assertRaises(ValueError):
            inspect_latest_snapshot(bytes(data))

    def test_unset_anchor_is_not_assumed_current_time(self):
        data = bytearray(self.fixture())
        data[32:34] = b"\xff\xff"
        result = inspect_latest_snapshot(bytes(data))
        self.assertIsNone(result.logger_start_local)
        self.assertIsNone(result.start_address)

    def test_does_not_read_past_first_erased_slot(self):
        data = bytearray(self.fixture())
        data[76:80] = bytes([2, 120, 45, 1])
        self.assertEqual(len(inspect_latest_snapshot(bytes(data)).records), 2)

    def test_rejects_bad_record_and_bad_start_date(self):
        data = bytearray(self.fixture())
        data[66] = 101
        with self.assertRaises(ValueError):
            inspect_latest_snapshot(bytes(data))
        data = bytearray(self.fixture())
        data[35] = 13
        with self.assertRaises(ValueError):
            inspect_latest_snapshot(bytes(data))
