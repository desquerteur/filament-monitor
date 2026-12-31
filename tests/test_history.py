"""Indexed projection and full-period statistics, without touching USB."""
import json
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path

from filament_monitor.history import DAY_MS, export_rows, window
from filament_monitor.storage import Store
from test_usb_observations import snapshot


class HistoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "db")
        self.start = int(datetime.fromisoformat("2026-01-01T10:00:00+00:00").timestamp()*1000)

    def capture(self, minute, records):
        self.store.add_usb_snapshot(snapshot(2, [108]*records), provenance="native_usb_capture",
                                    observed_at=f"2026-01-01T10:{minute:02d}:00Z")

    def test_nine_day_batch_one_minute_late_keeps_the_earlier_anchor(self):
        self.capture(0, 8)
        self.capture(2, 10)
        before = list(export_rows(self.store, self.start, self.start + DAY_MS))
        # Page 2 slot 10 to page 204 slot 42: exactly 12,960 new slots.
        full = snapshot(2, [108]*64)[64:320]
        after = snapshot(204, [108]*42)
        self.store.add_usb_snapshot(after[:64] + full*202 + after[64:],
                                    provenance="native_usb_capture",
                                    observed_at="2026-01-10T10:03:00Z")
        end = self.start + 10*DAY_MS
        rows = list(export_rows(self.store, self.start, end))
        self.assertEqual(rows[:3], before)
        self.assertEqual(len(rows[3:]), 12960)
        self.assertEqual(rows[3][0], "2026-01-01T10:02:30.000000+00:00")
        self.assertEqual(rows[-1][0], "2026-01-10T10:01:30.000000+00:00")
        self.assertEqual({r[1] for r in rows[3:]}, {"2026-01-10T10:03:00.000000+00:00"})
        self.assertEqual(len({r[0] for r in rows[3:]}), 12960)
        self.assertEqual(window(self.store, self.start, end)["estimates"], 12962)

        # Simulate the prior version's up-to-date but collapsed plot cache.
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE usb_plot SET moment=upper_us, estimated=0 WHERE capture=3")
            db.execute("UPDATE usb_plot_head SET digest=(SELECT sha256 FROM usb_snapshots WHERE id=3)")
        reopened = Store(self.store.path)
        self.assertEqual(list(export_rows(reopened, self.start, end)), rows)

    def test_projection_rebuild_repeat_and_clear(self):
        self.capture(0, 1)
        self.capture(5, 6)
        self.capture(6, 6)
        result = window(self.store, self.start, self.start+DAY_MS)
        self.assertEqual((result["count"], result["estimates"]), (5, 5))
        self.assertEqual(window(self.store,self.start+120000,self.start+240000)["count"], 2)
        with closing(self.store.connect()) as db, db:
            db.executescript("DROP TABLE usb_plot; DROP TABLE usb_plot_head;")
        self.store = Store(self.store.path)
        self.assertEqual(result, window(self.store, self.start, self.start+DAY_MS))
        self.store.clear_usb()
        self.assertEqual(window(self.store, self.start, self.start+DAY_MS)["count"], 0)

    def test_reordered_capture_removes_ambiguous_additions(self):
        self.capture(0, 1)
        self.capture(2, 3)
        self.capture(1, 2)
        self.capture(3, 4)
        self.assertEqual(window(self.store,self.start,self.start+DAY_MS)["count"],0)

    def test_extremes_gaps_and_mean_survive_reduction(self):
        with closing(self.store.connect()) as db, db:
            db.executemany("INSERT INTO usb_plot VALUES(?,?,?,?,?,?,?,?,?)", (
                ((self.start+i*60000)*1000, i, 256, 45 if i==12 else 10,
                 83 if i==21 else 20, 60, self.start*1000, (self.start+i*60000)*1000, 0)
                for i in range(3000) if not 30 <= i < 50))
        data = window(self.store, self.start, self.start+365*DAY_MS)
        self.assertEqual((data['count'],data['gaps']),(2980,1))
        self.assertLess(len(data['points']),100)
        self.assertAlmostEqual(data['mean_t'],10+35/2980)
        self.assertAlmostEqual(data['mean_h'],20+63/2980)
        self.assertEqual(max(x['humidity_rh'] for x in data['points']),83)
        self.assertEqual(max(x['temperature_c'] for x in data['points']),45)
        self.assertEqual(sum(r['break_before'] for r in data['points']),2)
        json.dumps(data,allow_nan=False)

    def test_five_minute_logger_connects_regular_readings_not_missing_slots(self):
        with closing(self.store.connect()) as db, db:
            db.executemany("INSERT INTO usb_plot VALUES(?,?,?,?,?,?,?,?,?)", (
                ((self.start+t*1000)*1000, i, 256+4*i, 20, 45, 300,
                 self.start*1000, (self.start+t*1000)*1000, 0)
                for i, t in enumerate([0, 300, 610, 1210, 1210])))
        data = window(self.store, self.start, self.start+DAY_MS)
        self.assertEqual(data["gaps"], 1)
        self.assertEqual([p["break_before"] for p in data["points"]],
                         [True, False, False, True, True])

    def test_invalid_window(self):
        for start,end in [(-1,20),(10,9),(20,20),(0,368*DAY_MS),(0,10**35)]:
            with self.assertRaises(ValueError):
                window(self.store,start,end)
