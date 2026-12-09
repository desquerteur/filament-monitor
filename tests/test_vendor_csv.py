import csv
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "normalize_vendor_csv.py"
HEADER = "Nummer\tAufzeichnungszeit\tTemperatur(°C)\tLuftfeuchtigkeit(%)\n"


class VendorCsvTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name) / "input.csv"
        self.output = Path(self.temp.name) / "output.csv"

    def run_cli(self, timezone="+01:00"):
        return subprocess.run([sys.executable, str(SCRIPT), str(self.source), str(self.output), "--timezone", timezone, "--kind", "demo"], capture_output=True, text=True)

    def write(self, body, encoding="utf-16"):
        self.source.write_text(body, encoding=encoding)

    def test_fixed_offset(self):
        self.write(HEADER + " 1\t 2019-06-09 13:27:51\t 22.8\t 44\n")
        self.assertEqual(self.run_cli().returncode, 0)
        with self.output.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(rows[0], {"timestamp": "2019-06-09T12:27:51Z", "temperature_c": "22.8", "humidity_pct": "44.0", "source": "FreeTec vendor export", "kind": "demo"})

    def test_invalid_is_atomic(self):
        for content in ["wrong\n", HEADER + "1\t2019-06-09 13:27:51\t22\t101\n", HEADER + "1\t2019-06-09 13:27:51\tnan\t40\n"]:
            with self.subTest(content=content):
                self.write(content)
                self.assertNotEqual(self.run_cli().returncode, 0)
                self.assertFalse(self.output.exists())

    def test_encoding_and_no_overwrite(self):
        self.write(HEADER, "utf-8")
        self.assertNotEqual(self.run_cli().returncode, 0)
        self.write(HEADER)
        self.output.write_text("keep", encoding="utf-8")
        self.assertNotEqual(self.run_cli().returncode, 0)
        self.assertEqual(self.output.read_text(encoding="utf-8"), "keep")

    def test_dst(self):
        try:
            ZoneInfo("Europe/Berlin")
        except ZoneInfoNotFoundError:
            self.skipTest("timezone database unavailable")
        for stamp in ("2024-03-31 02:30:00", "2024-10-27 02:30:00"):
            self.write(HEADER + f"1\t{stamp}\t22\t40\n")
            self.assertNotEqual(self.run_cli("Europe/Berlin").returncode, 0)
            self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
