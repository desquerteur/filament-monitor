import hashlib
import io
import json
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from filament_monitor import __main__, device_capture, usb_probe
from filament_monitor.server import make_server
from filament_monitor.storage import Store


_FIRST = "2026-12-09T14:30:01Z"
_SECOND = "2026-12-09T14:31:01+00:00"
_THIRD = "2026-12-09T14:32:01+00:00"


def fixture(record_count=2, *, marker=b"PRIVATE!", interval=1):
    """Synthetic latest-page capture, with private bytes and a plausible local anchor."""
    prefix = bytearray(32)
    prefix[:8] = bytes([255, interval, 82, 255, 0, 255, 1, 5])
    prefix[8:16] = marker
    anchor = bytearray(32)
    anchor[:8] = bytes([1, 0, 26, 12, 9, 14, 30, 0])
    page = bytearray(b"\xff" * 256)
    for index in range(record_count):
        page[index * 4:index * 4 + 4] = bytes([2, 108 + index * 2, 39 + index, 1])
    return bytes(prefix + anchor + page + prefix)


class DeviceSnapshotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict("os.environ", {"LOCALAPPDATA": temp.name})
        env.start()
        self.addCleanup(env.stop)
        self.store = Store(self.root / "readings.sqlite3")

    def import_file(self, data, observed_at=_FIRST):
        path = self.root / "synthetic.bin"
        path.write_bytes(data)
        return device_capture.import_usb_snapshot(self.store, path, observed_at=observed_at)

    def test_import_sanitizes_and_keeps_stored_records_separate(self):
        payload = fixture()
        self.store.add(timestamp=_FIRST, temperature_c=31, humidity_pct=20, source="fixture", kind="demo")
        with patch.object(usb_probe, "_capture", side_effect=AssertionError("unexpected USB access")):
            count = self.import_file(payload)
        self.assertEqual(count, 2)
        self.assertEqual(self.store.readings(kind="live"), [])
        self.assertEqual(self.store.stats(kind="demo")["count"], 1)

        snapshot = self.store.usb_snapshot()["snapshot"]
        self.assertEqual(snapshot["observed_at"], "2026-12-09T14:30:01.000000+00:00")
        self.assertEqual(snapshot["sha256"], hashlib.sha256(payload).hexdigest())
        self.assertEqual(snapshot["provenance"], "operator_imported_capture")
        self.assertFalse(snapshot["transport_verified"])
        self.assertEqual(snapshot["configuration"], {"interval_seconds": 60})
        self.assertEqual(snapshot["page"], 82)
        self.assertIsNone(snapshot["stored_records_changed_since_previous_capture"])
        self.assertEqual(snapshot["records"][0], {
            "address": 0x5200, "temperature_c": 22.0, "humidity_rh": 39,
            "interval_seconds": 60, "recorded_at": None,
        })
        self.assertTrue(all(record["recorded_at"] is None for record in snapshot["records"]))
        self.assertNotIn("PRIVATE!", json.dumps(snapshot))
        with closing(self.store.connect()) as conn:
            document = conn.execute("SELECT snapshot_json FROM usb_snapshots").fetchone()[0]
        self.assertEqual(set(json.loads(document)), {"records", "configuration", "page"})
        self.assertNotIn("PRIVATE!", document)
        self.assertNotIn("14:30:00", document)  # Logger-local anchor is not a sample timestamp.

    def test_repeated_and_backdated_pages_do_not_inflate_latest_metrics(self):
        self.import_file(fixture(record_count=1))
        self.import_file(fixture(), _THIRD)
        changed = self.store.usb_snapshot()["snapshot"]
        self.assertTrue(changed["stored_records_changed_since_previous_capture"])
        self.assertEqual(changed["metrics"]["count"], 2)

        # A privately stored field/config change does not establish a stored record change.
        self.import_file(fixture(marker=b"SECRETS!", interval=2), _SECOND)
        latest = self.store.usb_snapshot()["snapshot"]
        self.assertEqual(latest["observed_at"], "2026-12-09T14:32:01.000000+00:00")
        self.assertFalse(latest["stored_records_changed_since_previous_capture"])
        self.assertEqual(latest["metrics"], {
            "count": 2,
            "temperature_c": {"min": 22.0, "max": 22.2, "average": 22.1},
            "humidity_rh": {"min": 39, "max": 40, "average": 39.5},
        })
        with closing(self.store.connect()) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM usb_snapshots").fetchone()[0], 3)

    def test_valid_capture_with_no_records_is_not_no_capture(self):
        self.import_file(fixture(record_count=0))
        snapshot = self.store.usb_snapshot()["snapshot"]
        self.assertEqual(snapshot["records"], [])
        self.assertEqual(snapshot["metrics"]["count"], 0)
        for field in ("temperature_c", "humidity_rh"):
            self.assertEqual(snapshot["metrics"][field], {"min": None, "max": None, "average": None})

    def test_history_export_is_sanitized_oldest_first_and_exclusive(self):
        self.import_file(fixture(), _THIRD)
        self.import_file(fixture(record_count=1))
        target = self.root / "captures.jsonl"
        argv = ["--db", str(self.store.path), "export-usb-snapshots", str(target)]
        with patch.object(usb_probe, "_capture", side_effect=AssertionError("unexpected USB access")), redirect_stdout(
            io.StringIO(),
        ), redirect_stderr(io.StringIO()):
            self.assertEqual(__main__.main(argv), 0)
            output = target.read_text(encoding="utf-8")
            self.assertEqual(__main__.main(argv), 1)
            self.assertEqual(target.read_text(encoding="utf-8"), output)
        first, last = map(json.loads, output.splitlines())
        self.assertEqual(first["source"], "FreeTec USB stored records")
        self.assertEqual(first["snapshot"]["observed_at"], "2026-12-09T14:30:01.000000+00:00")
        self.assertEqual(last["snapshot"]["observed_at"], "2026-12-09T14:32:01.000000+00:00")
        self.assertEqual(first["snapshot"]["metrics"]["count"], 1)
        self.assertEqual(last["snapshot"]["metrics"]["count"], 2)
        self.assertEqual(last, self.store.usb_snapshot())
        self.assertTrue(all(
            record["recorded_at"] is None
            for envelope in (first, last)
            for record in envelope["snapshot"]["records"]
        ))
        self.assertNotIn("PRIVATE!", output)

    def test_bad_timestamp_or_capture_preserves_previous_snapshot(self):
        self.import_file(fixture())
        previous = self.store.usb_snapshot()
        for bad_timestamp in ("2026-12-09", "2026-12-09T14:31:01", "2026-12-09T15:31:01+01:00", "invalidZ"):
            with self.subTest(bad_timestamp=bad_timestamp), self.assertRaises(ValueError):
                self.import_file(fixture(record_count=1), bad_timestamp)
        invalid_record = bytearray(fixture())
        invalid_record[66] = 101
        for payload in (fixture()[:-1], fixture() + b"x", bytes(invalid_record)):
            with self.subTest(size=len(payload)), self.assertRaises(ValueError):
                self.import_file(payload, _SECOND)
        self.assertEqual(self.store.usb_snapshot(), previous)
        with closing(self.store.connect()) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM usb_snapshots").fetchone()[0], 1)

    def test_usb_snapshot_endpoint_empty_then_populated_and_readonly(self):
        with make_server(self.store, port=0) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            endpoint = f"http://127.0.0.1:{server.server_address[1]}/api/usb-snapshot"
            try:
                with urlopen(endpoint, timeout=3) as response:
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                    self.assertEqual(json.load(response), {
                        "source": "FreeTec USB stored records",
                        "latestpage_only": True,
                        "recorded_at_known": False,
                        "timestamp_basis": "host_capture_time_only",
                        "snapshot": None,
                    })
                self.import_file(fixture())
                with urlopen(endpoint, timeout=3) as response:
                    result = json.load(response)
                    self.assertEqual(result, self.store.usb_snapshot())
                    self.assertEqual(result["snapshot"]["metrics"]["count"], 2)
                for request, status in (
                    (Request(endpoint, method="POST"), 405),
                    (Request(endpoint + "?kind=demo"), 400),
                    (Request(endpoint, headers={"Host": "invalid.example"}), 403),
                ):
                    with self.assertRaises(HTTPError) as error:
                        urlopen(request, timeout=3)
                    with error.exception as response:
                        self.assertEqual(response.code, status)
            finally:
                server.shutdown()
                thread.join(timeout=3)

    def test_synthetic_native_capture_is_one_probe_and_keeps_raw_local(self):
        ops_root = self.root / "ops"
        payload = fixture()

        def fake_probe(path, *, latest_page):
            self.assertTrue(latest_page)
            self.assertEqual(path.parent, ops_root / "captures")
            self.assertEqual(path.suffix, ".bin")
            path.write_bytes(payload)
            return payload

        with patch.object(usb_probe, "_OPS_ROOT", ops_root), patch.object(
            usb_probe, "_capture", side_effect=fake_probe,
        ) as probe, redirect_stdout(io.StringIO()):
            self.assertEqual(device_capture.run_collector(self.store), 0)
        probe.assert_called_once()
        raw_file = probe.call_args.args[0]
        self.assertEqual(raw_file.read_bytes(), payload)
        snapshot = self.store.usb_snapshot()["snapshot"]
        self.assertTrue(snapshot["transport_verified"])
        self.assertEqual(snapshot["provenance"], "native_usb_capture")
        self.assertTrue(snapshot["observed_at"].endswith("+00:00"))
        self.assertNotIn(raw_file.name, json.dumps(snapshot))

    def test_collector_failure_logs_safely_and_preserves_a_good_snapshot(self):
        self.import_file(fixture())
        previous = self.store.usb_snapshot()
        for probe_result in (usb_probe.ProbeTimeout("sensitive path"), b"bad bytes"):
            with self.subTest(probe_result=type(probe_result)), patch.object(
                usb_probe, "_OPS_ROOT", self.root / "ops",
            ), patch.object(usb_probe, "_capture") as probe, redirect_stderr(io.StringIO()) as errors:
                if isinstance(probe_result, Exception):
                    probe.side_effect = probe_result
                else:
                    probe.return_value = probe_result
                self.assertEqual(device_capture.run_collector(self.store), 1)
                probe.assert_called_once()
                self.assertIn("Capture failed:", errors.getvalue())
                self.assertNotIn("sensitive path", errors.getvalue())
        self.assertEqual(self.store.usb_snapshot(), previous)

    def test_watch_waits_after_failure_and_success_without_immediate_retry(self):
        events = []

        def try_once(_):
            events.append("capture")
            if events.count("capture") == 1:
                raise device_capture.CaptureError("test failure")
            return _SECOND, 2

        def wait(seconds):
            events.append(seconds)
            if events.count(seconds) == 2:
                raise KeyboardInterrupt

        with patch.object(device_capture, "capture_once", side_effect=try_once), patch.object(
            device_capture, "sleep", side_effect=wait,
        ), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(__main__.main(["--db", str(self.store.path), "capture-usb", "--watch"]), 0)
        self.assertEqual(events, ["capture", 60, "capture", 60])

    def test_bad_watch_options_do_not_trigger_transport(self):
        with patch.object(device_capture, "capture_once", side_effect=AssertionError("unexpected USB access")):
            for options in (["--interval", "60"], ["--watch", "--interval", "59"],
                            ["--watch", "--interval", "86401"]):
                with self.subTest(options=options), redirect_stderr(io.StringIO()) as errors:
                    self.assertEqual(__main__.main([
                        "--db", str(self.store.path), "capture-usb", *options,
                    ]), 1)
                    self.assertIn("--interval", errors.getvalue())

    def test_ordinary_serve_does_not_run_acquisition(self):
        with patch.object(__main__, "make_server") as server, patch.object(
            device_capture, "run_collector", side_effect=AssertionError("unexpected acquisition"),
        ) as collector, patch.object(
            usb_probe, "_capture", side_effect=AssertionError("unexpected USB access"),
        ) as probe, redirect_stdout(io.StringIO()):
            self.assertEqual(__main__.main(["--db", str(self.store.path), "serve"]), 0)
        collector.assert_not_called()
        probe.assert_not_called()
        server.return_value.__enter__.return_value.serve_forever.assert_called_once_with()
