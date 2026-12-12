"""Offline desktop tests: no browser or sensor required."""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.request import urlopen

from filament_monitor.desktop import Poller
from filament_monitor.device_capture import CaptureError, collector_lock
from filament_monitor.server import make_server
from filament_monitor.storage import Store


class DesktopTests(unittest.TestCase):
    def test_disconnect_then_recover_and_stop(self):
        poller = Poller()
        states = []

        def wait(seconds):
            self.assertEqual(seconds, 60)
            states.append(poller.status)
            return len(states) == 2

        observed = "2026-01-01T10:00:00+00:00"
        poller.stop.wait = wait
        with patch("filament_monitor.desktop.capture_once",
                   side_effect=[CaptureError("Unavailable"), (observed, 5)]) as capture:
            poller.run(Mock())
        self.assertEqual(capture.call_count, 2)
        self.assertEqual(states, [{"state": "waiting", "message": "Unavailable"},
                                  {"state": "captured", "observed_at": observed, "count": 5}])

    def test_shutdown_skips_next_attempt(self):
        poller = Poller()
        poller.stop.set()
        with patch("filament_monitor.desktop.capture_once") as read:
            poller.run(Mock())
            read.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "Windows lease")
    def test_lease_is_exclusive_then_reusable(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {"LOCALAPPDATA": folder}):
            with collector_lock():
                with self.assertRaises(RuntimeError), collector_lock():
                    self.fail("duplicate lease")
            with collector_lock():
                pass

    def test_api_exposes_only_current_poller_state(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / "db.sqlite3")
            poller = Poller()
            with make_server(store, port=0, collection=poller) as server:
                host, port = server.server_address
                self.assertEqual(host, "127.0.0.1")
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    for state in ("checking", "waiting"):
                        poller.status = {"state": state}
                        with urlopen(f"http://127.0.0.1:{port}/api/status", timeout=5) as response:
                            self.assertEqual(json.load(response)["collection"], poller.status)
                finally:
                    server.shutdown()
                    thread.join()
