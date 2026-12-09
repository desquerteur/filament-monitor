import unittest
from filament_monitor.freetec import inspect_latest_snapshot


class LatestSnapshotTests(unittest.TestCase):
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
