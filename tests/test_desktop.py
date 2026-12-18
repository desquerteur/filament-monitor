"""Offline desktop tests: no browser or sensor required."""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.request import urlopen

from filament_monitor.desktop import Poller, serve
from filament_monitor.device_capture import CaptureError, collector_lock
from filament_monitor.server import make_server
from filament_monitor.storage import Store


class DesktopTests(unittest.TestCase):
    def test_pc_interval_persists_without_triggering_a_read(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            poller = Poller(root)
            self.assertEqual(poller.poll_seconds, 60)
            poller.set_poll_seconds(300)
            self.assertEqual(Poller(root).poll_seconds, 300)
            self.assertFalse(poller.wake.is_set())
            with patch("filament_monitor.desktop.time.monotonic", side_effect=[0, 61, 299, 300]), \
                    patch.object(poller.wake, "wait", return_value=False) as wait, \
                    patch.object(poller, "present", return_value=True):
                poller.wait_for_change(True)
                self.assertEqual([c.args[0] for c in wait.call_args_list], [3, 1])
            with self.assertRaises(ValueError):
                poller.set_poll_seconds(1)
            poller.set_poll_seconds(60)
            self.assertEqual(Poller(root).poll_seconds, 60)

    def test_disconnect_then_recover_and_stop(self):
        poller = Poller()
        states = []

        def wait(connected):
            self.assertEqual(connected, bool(states))
            states.append(poller.status)
            if len(states) == 2:
                poller.close()

        observed = "2026-01-01T10:00:00+00:00"
        poller.wait_for_change = wait
        poller.present = lambda: None
        with patch("filament_monitor.desktop.capture_once",
                   side_effect=[CaptureError("Unavailable"), (observed, 5)]) as capture:
            poller.run(Mock())
        self.assertEqual(capture.call_count, 2)
        self.assertEqual(states, [{"state": "waiting", "message": "Unavailable"},
                                  {"state": "captured", "observed_at": observed, "count": 5}])

    def test_repeated_reconnect_and_removal_during_read(self):
        poller = Poller()
        sequence = iter([False, False, True, True, False, False, False,
                         True, True, False, False, False, True, True])
        poller.present = lambda: next(sequence)
        states = []

        def capture(store):
            states.append(poller.status["state"])
            if len(states) in (1, 3, 5):
                raise CaptureError("Disconnected")
            if len(states) == 6:
                poller.close()
            return "2026-01-01T10:00:00+00:00", 5

        with patch("filament_monitor.desktop.capture_once", side_effect=capture), \
                patch.object(poller.wake, "wait", return_value=False):
            poller.run(Mock())
        self.assertEqual(states, ["checking", "reading"] * 3)
        self.assertEqual(poller.status["state"], "captured")

    def test_retry_interrupts_wait_and_coalesces_during_read(self):
        poller = Poller()
        poller.present = lambda: False
        attempts = []

        def capture(store):
            attempts.append(True)
            if len(attempts) == 1:
                poller.retry()
                poller.retry()
                raise CaptureError("Unplugged during read")
            poller.close()
            return "2026-01-01T10:00:00+00:00", 5

        with patch("filament_monitor.desktop.capture_once", side_effect=capture):
            worker = threading.Thread(target=poller.run, args=(Mock(),))
            worker.start()
            worker.join(2)
            poller.close()
            worker.join(2)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(poller.status["state"], "captured")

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

    def test_request_loop_retries_after_accept_error(self):
        stop, server = Mock(), Mock()
        stop.is_set.side_effect = [False, False, True]
        stop.wait.return_value = False
        server.handle_request.side_effect = [OSError(), None]
        serve(server, stop)
        self.assertEqual(server.handle_request.call_count, 2)
