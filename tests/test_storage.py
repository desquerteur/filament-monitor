import io
import tempfile
import unittest
from pathlib import Path
from filament_monitor.storage import Store

class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "readings.sqlite3")

    def add(self, **overrides):
        row = dict(timestamp="2026-12-09T12:00:00Z", temperature_c=20,
                   humidity_pct=40, source="CSV import", kind="demo")
        row.update(overrides)
        self.store.add(**row)

    def test_persistence_and_separate_demo_from_live(self):
        self.add()
        self.add(kind="live", temperature_c=30)
        reopened = Store(self.store.path)
        self.assertEqual(len(reopened.readings(kind="demo")), 1)
        self.assertEqual(reopened.readings()[0]["temperature_c"], 30)

    def test_normalizes_utc_and_sorts_latest_first(self):
        self.add(timestamp="2026-12-09T12:00:00+00:00")
        self.add(timestamp="2026-12-10T12:00:00Z", temperature_c=25)
        rows = self.store.readings(kind="demo", limit=1)
        self.assertEqual(rows[0]["timestamp"], "2026-12-10T12:00:00.000000Z")
        self.assertEqual(rows[0]["temperature_c"], 25)

    def test_rejects_malformed_values(self):
        invalid = [
            {"temperature_c": float("nan")}, {"temperature_c": float("inf")},
            {"temperature_c": -81}, {"temperature_c": 151},
            {"temperature_c": True}, {"humidity_pct": -1},
            {"humidity_pct": 101}, {"humidity_pct": "nan"},
            {"timestamp": "2026-01-01"}, {"timestamp": "2026-01-01T10:00:00"},
            {"timestamp": "2026-01-01T10:00:00+01:00"},
            {"timestamp": "not-a-date"}, {"source": ""}, {"source": "a\nb"},
            {"source": "x"*129}, {"kind": "simulated"},
        ]
        for change in invalid:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.add(**change)
        self.assertEqual(self.store.stats(kind="demo")["count"], 0)

    def test_stats_are_unlimited_and_empty_stats_are_null(self):
        self.assertEqual(self.store.stats()["temperature_c"],
                         {"min": None, "max": None, "mean": None})
        self.add(temperature_c=20, humidity_pct=40)
        self.add(temperature_c=30, humidity_pct=60)
        stats = self.store.stats(kind="demo")
        self.assertEqual(stats["count"], 2)
        self.assertEqual(stats["temperature_c"], {"min": 20, "max": 30, "mean": 25})
        self.assertEqual(stats["humidity_pct"]["mean"], 50)

    def test_query_bounds(self):
        for limit in [0, -1, 10001, True, 1.5]:
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                self.store.readings(limit=limit)
        with self.assertRaises(ValueError):
            self.store.readings(kind="all")

    def test_csv_roundtrip_and_atomic_rejection(self):
        self.add(source="sensor, one")
        output = io.StringIO()
        self.store.export_csv(output, kind="demo")
        other = Store(Path(self.temp.name) / "other.sqlite3")
        self.assertEqual(other.import_csv(io.StringIO(output.getvalue()), kind="demo"), 1)
        self.assertEqual(other.readings(kind="demo")[0]["source"], "sensor, one")
        with self.assertRaises(ValueError):
            other.import_csv(io.StringIO(output.getvalue()), kind="live")
        invalid = ("timestamp,temperature_c,humidity_pct,source\n"
                   "2026-12-09T12:00:00Z,20,40,ok\n"
                   "2026-12-09T12:00:00Z,20,999,bad\n")
        with self.assertRaises(ValueError):
            other.import_csv(io.StringIO(invalid), kind="demo")
        self.assertEqual(other.stats(kind="demo")["count"], 1)
        with self.assertRaises(ValueError):
            other.import_csv(io.StringIO("oops\n1\n"), kind="demo")

    def test_formula_sources_rejected(self):
        for source in ["=HYPERLINK(1)", "+SUM(1)", "-2+3", "@SUM(1)", "  =1"]:
            with self.subTest(source=source), self.assertRaises(ValueError):
                self.add(source=source)

    def test_oversized_csv_is_atomic(self):
        text = "timestamp,temperature_c,humidity_pct,source\n"
        text += "2026-12-09T12:00:00Z,20,40,ok\n" * 100001
        with self.assertRaises(ValueError):
            self.store.import_csv(io.StringIO(text), kind="demo")
        self.assertEqual(self.store.stats(kind="demo")["count"], 0)


class CliTests(unittest.TestCase):
    def test_cli_import_export_and_error(self):
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fixture = root / "input.csv"
            fixture.write_text(
                "timestamp,temperature_c,humidity_pct,source\n"
                "2026-12-09T12:00:00Z,20,40,fixture\n", encoding="utf-8")
            command = [sys.executable, "-m", "filament_monitor", "--db", str(root / "db.sqlite3")]
            result = subprocess.run(command + ["import", str(fixture), "--kind", "demo"],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            output = root / "output.csv"
            result = subprocess.run(command + ["export", str(output), "--kind", "demo"],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("fixture,demo", output.read_text(encoding="utf-8"))
            result = subprocess.run(command + ["export", str(output), "--kind", "demo"],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            result = subprocess.run(command + ["serve", "--host", "0.0.0.0"],
                                    capture_output=True, text=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)
