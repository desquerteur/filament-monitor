"""CSV round trips against isolated SQLite stores; no hardware or network."""
import csv
import io
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from filament_monitor import csv_import, history
from filament_monitor.csv_import import InputError, read_csv
from filament_monitor.storage import Store

NORMAL = "timestamp,temperature_c,humidity_pct,source,kind\n"
ROW = "2026-03-01T22:35:12Z,20.1,50,test,demo\n"
VENDOR = "Nummer\tAufzeichnungszeit\tTemperatur(°C)\tLuftfeuchtigkeit(%)\r\n"
USB = "estimated_at_utc,first_seen_utc,address,temperature_c,humidity_rh,interval_seconds\n"


class ImportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "archive.sqlite")

    def commit(self, payload, **kw):
        preview = read_csv(self.store, payload, **kw)
        self.assertEqual(preview, read_csv(self.store, payload, confirm=preview["digest"], **kw))
        return preview

    def reject(self, payload, code, line=None, **kw):
        with self.assertRaises(InputError) as caught:
            read_csv(self.store, payload, **kw)
        self.assertEqual(caught.exception.code, code)
        if line is not None:
            self.assertEqual(caught.exception.line, line)

    def test_preview_sorted_bounds_duplicate_identity_and_round_trip(self):
        data = (NORMAL + ROW + ROW.replace("Z", ".000000+00:00") +
                ROW.replace("2026", "2024") + ROW.replace("test", '"a,b"')).encode()
        before = self.store.path.read_bytes()
        p = read_csv(self.store, data)
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual((p["kind"], p["format"]), ("demo", "normalized"))
        self.assertEqual((p["rows"], p["duplicates"], p["added"]), (4, 1, 3))
        self.assertEqual(p["first"], "2024-03-01T22:35:12.000000Z")
        self.assertEqual(p["last"], "2026-03-01T22:35:12.000000Z")
        self.assertEqual(read_csv(self.store, data, confirm=p["digest"]), p)
        self.assertEqual(self.commit(data)["duplicates"], 4)
        self.assertEqual(self.store.stats()["count"], 0)
        self.assertEqual(self.store.stats(kind="demo")["count"], 3)
        output = io.StringIO()
        self.store.export_csv(output, kind="demo")
        self.assertEqual(self.commit(output.getvalue().encode())["added"], 0)
        self.assertEqual(self.commit(data.replace(b"demo", b"live"))["added"], 3)

    def test_normalized_excel_optional_kind_and_reordered_fields(self):
        data = ('source;temperature_c;humidity_pct;timestamp\r\n'
                '"böx; A";-2,75;81,3;2026-01-01T15:40:00Z\r\n').encode("utf-8-sig")
        self.assertEqual(self.commit(data)["kind"], "live")
        row, = self.store.readings()
        self.assertEqual((row["source"], row["temperature_c"], row["humidity_pct"]), ("böx; A", -2.75, 81.3))

    def test_usb_export_and_excel_preserve_address_and_time_basis(self):
        with closing(self.store.connect()) as db, db:
            db.executemany("INSERT INTO usb_plot VALUES (?,?,?,?,?,?,?,?,?)", (
                (t, 1, addr, 22.8, 41, 60, 0, 4_000_000, est)
                for t, addr, est in ((1_500_000, 256, 1), (4_000_000, 260, 0), (4_000_000, 264, 0))))
            schema = db.execute("PRAGMA schema_version").fetchone()[0]
        output = io.StringIO()
        csv.writer(output).writerows(history.export_rows(self.store, 0, 5000))
        data = output.getvalue()
        p = self.commit(data.encode())
        self.assertEqual((p["format"], p["added"], p["first"]), ("usb", 3, "1970-01-01T00:00:01.500000Z"))
        excel = data.replace(",", ";").replace("22.8", "22,8").encode("utf-8-sig")
        self.assertEqual(self.commit(excel)["duplicates"], 3)
        rows = self.store.readings()
        self.assertIn("estimated", rows[-1]["source"])
        self.assertIn("first seen", rows[0]["source"])
        self.assertNotEqual(rows[0]["source"], rows[1]["source"])
        with closing(self.store.connect()) as db:
            self.assertEqual(schema, db.execute("PRAGMA schema_version").fetchone()[0])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM usb_plot").fetchone()[0], 3)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM usb_snapshots").fetchone()[0], 0)

    def test_vendor_fixed_offset_conversion_and_converter_identity(self):
        data = (VENDOR + " 1\t 2019-06-09 13:27:51\t 22,8\t 44\r\n").encode("utf-16")
        p = self.commit(data, offset="+01:30")
        self.assertEqual((p["format"], p["kind"], p["first"]), ("vendor", "live", "2019-06-09T11:57:51.000000Z"))
        converted = (NORMAL + "2019-06-09T11:57:51Z,22.8,44,FreeTec vendor export,live\n").encode()
        self.assertEqual(self.commit(converted)["added"], 0)
        self.assertEqual(read_csv(self.store, data, offset="-02:00")["first"], "2019-06-09T15:27:51.000000Z")
        self.reject(data, "time", offset="+24:00")
        self.reject(data, "time", offset="+00:60")
        self.reject(converted, "time", offset="+02:00")

    def test_default_vendor_uses_local_rules_for_each_date(self):
        try:
            berlin = ZoneInfo("Europe/Berlin")
        except ZoneInfoNotFoundError:
            self.skipTest("timezone database unavailable")

        class LocalDateTime(datetime):
            def astimezone(self, tz=None):
                local = self if self.tzinfo else self.replace(tzinfo=berlin)
                return datetime.astimezone(local, tz or berlin)

        def data(*stamps):
            return (VENDOR + "".join(f"{i}\t{stamp}\t21\t45\n" for i, stamp in enumerate(stamps))).encode("utf-16")

        with patch.object(csv_import, "datetime", LocalDateTime):
            p = read_csv(self.store, data("2026-01-01 10:00:00", "2026-07-01 10:00:00"))
            self.assertEqual(p["first"], "2026-01-01T09:00:00.000000Z")
            self.assertEqual(p["last"], "2026-07-01T08:00:00.000000Z")
            for stamp in ("2026-03-29 02:30:00", "2026-10-25 02:30:00"):
                self.reject(data(stamp), "vendor_time", 2)
                self.assertEqual(read_csv(self.store, data(stamp), offset="+01:00")["rows"], 1)

    def test_confirmation_binds_payload_offset_and_exact_missing_records(self):
        data = (VENDOR + "1\t2026-06-01 09:00:00\t21\t43\n").encode("utf-16")
        token = read_csv(self.store, data, offset="+02:00")["digest"]
        self.reject(data, "preview", confirm=token, offset="+01:00")
        self.reject((NORMAL + ROW).encode(), "preview", confirm=token)
        self.assertEqual(self.store.readings(), [])
        other = ROW.replace("test", "other")
        self.commit((NORMAL + ROW).encode())
        both = (NORMAL + ROW + other).encode()
        token = read_csv(self.store, both)["digest"]
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE readings SET source='other'")
        self.reject(both, "preview", confirm=token)
        self.assertEqual(self.store.stats(kind="demo")["count"], 1)

    def test_bad_rows_and_limits_never_leave_a_partial_import(self):
        for suffix, code in (
            (ROW.replace("demo", "live"), "mixed"),
            (ROW.replace("2026", "1969"), "time"),
            (ROW.replace("2026", "9999"), "time"),
            (ROW.replace("Z", "+02:00"), "time"),
            (ROW.replace("50", "101"), "row"),
            (ROW.replace("20.1", "nan"), "row"),
            (ROW.replace("test", " =2+2"), "row"),
            (ROW.replace("test", "a\x00b"), "row"),
            (ROW.replace("test", "a" * 129), "row"),
            (ROW.rstrip() + ",extra", "row"),
            ('"unfinished', "row"),
            ("," * 5000, "row"),
        ):
            with self.subTest(suffix=suffix[:60]):
                self.reject((NORMAL + ROW + suffix).encode(), code, 3, confirm="nomatch")
        self.reject(b"\xff\x01", "format")
        self.reject(b"unknown\n", "format", 1)
        self.reject(b"", "empty")
        self.reject(NORMAL.encode(), "empty")
        self.reject((USB + ",2026-01-01T12:00Z,bad,25,48,60").encode(), "row", 2)
        self.reject((USB + "2026-01-01T12:01Z,2026-01-01T12:00Z,256,25,48,60").encode(), "time", 2)
        self.reject((VENDOR + "1\t2026-01-01 12:00:00\t22\t-1").encode("utf-16"), "row", 2)
        with patch.object(csv_import, "MAX_ROWS", 1):
            self.reject((NORMAL + ROW * 2).encode(), "size", 3)
        with patch.object(csv_import, "MAX_BYTES", 10):
            self.reject((NORMAL + ROW).encode(), "size")
        self.assertEqual(self.store.readings(kind="demo"), [])
        self.assertEqual(self.store.readings(), [])

    def test_rollback_on_write_failure_and_busy(self):
        data = (NORMAL + ROW + ROW.replace("2026", "2027")).encode()
        token = read_csv(self.store, data)["digest"]
        with closing(self.store.connect()) as db, db:
            db.execute("""CREATE TRIGGER fail BEFORE INSERT ON readings
                          WHEN (SELECT count(*) FROM readings) = 1
                          BEGIN SELECT RAISE(FAIL,'simulated failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            read_csv(self.store, data, confirm=token)
        self.assertEqual(self.store.readings(kind="demo"), [])
        with closing(self.store.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            with patch.object(self.store, "connect", lambda: sqlite3.connect(self.store.path, timeout=0)):
                self.reject(data, "busy", confirm=token)
        self.assertEqual(self.store.readings(kind="demo"), [])
