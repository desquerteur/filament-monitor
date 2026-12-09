import unittest
from filament_monitor.freetec import decode_record, inspect_config_prefix


class FreeTecDecoderTests(unittest.TestCase):
    def config(self):
        data = bytearray(32)
        data[0:8] = bytes([255, 1, 1, 1, 0, 255, 1, 0])
        data[8:16] = b"PRIVATE!"
        return data

    def test_sanitized_config(self):
        result = inspect_config_prefix(bytes(self.config()))
        self.assertEqual(result.interval_minutes, 1)
        self.assertEqual(result.temperature_display_unit, "C")
        self.assertNotIn("PRIVATE", repr(result))
        self.assertEqual(result.config_version, "0100")

    def test_rejects_implausible_config(self):
        for index, value in [(0, 1), (1, 0), (1, 241), (2, 0), (3, 2), (5, 1)]:
            data = self.config()
            data[index] = value
            with self.subTest(index=index, value=value), self.assertRaises(ValueError):
                inspect_config_prefix(bytes(data))
        with self.assertRaises(ValueError):
            inspect_config_prefix(bytes(31))

    def test_record_units_sign_and_erased(self):
        self.assertEqual(decode_record(bytes([2, 108, 40, 1])), (22.0, 40, 1))
        self.assertEqual(decode_record(bytes([128, 194, 80, 5])), (20.6, 80, 5))
        self.assertEqual(decode_record(bytes([0, 194, 80, 5])), (-20.6, 80, 5))
        self.assertEqual(decode_record(bytes([130, 108, 40, 1])), (-22.0, 40, 1))
        self.assertIsNone(decode_record(bytes([255]*4)))

    def test_rejects_bad_record(self):
        for data in [bytes(3), bytes([2, 108, 101, 1]), bytes([2, 108, 40, 0]), bytes([3, 255, 40, 1])]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                decode_record(data)
