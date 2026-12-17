"""Only synthetic events; no application, device or live data folder."""
import ast
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from filament_monitor import diagnostics
from filament_monitor.storage import validate_kind


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "app"
        self.log = self.folder / "diagnostics.log"
        self.enterContext(patch.object(diagnostics, "_path", None))
        self.process_hook = self.enterContext(patch.object(sys, "excepthook", Mock()))
        self.thread_hook = self.enterContext(patch.object(threading, "excepthook", Mock()))
        diagnostics.install(self.folder)

    def test_desktop_and_server_event_literals_are_accepted(self):
        for module in ("desktop", "server"):
            source = Path(diagnostics.__file__).with_name(module + ".py")
            for node in ast.walk(ast.parse(source.read_text(encoding="utf-8-sig"))):
                if (isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant)
                        and ast.unparse(node.func) in {"diagnostics.record", "diagnostics.error"}):
                    self.assertIn(node.args[0].value, diagnostics._EVENTS, f"{module}:{node.lineno}")

    def test_only_fixed_codes_types_and_application_locations(self):
        diagnostics.record("app_start")
        diagnostics.record("private_id")
        diagnostics.record("app_stop\nforged")
        try:
            validate_kind("private")
        except ValueError as exc:
            diagnostics.error("server_error", exc)
        else:
            self.fail("An invalid kind must be rejected")

        class PrivateName(Exception):
            def __str__(self):
                raise AssertionError("Never stringify exceptions")

        diagnostics.error("app_error", PrivateName("secret"))
        diagnostics.error("secret", RuntimeError("secret"))
        lines = self.log.read_text().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertRegex(lines[0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ app_start$")
        self.assertRegex(lines[1], r"Z server_error ValueError storage:\d+$")
        self.assertTrue(lines[2].endswith(" app_error Exception"))

    def test_hooks_chain_once_and_do_not_copy_messages_or_thread_names(self):
        diagnostics.install(self.folder)

        def fail():
            raise RuntimeError("sensitive content")

        worker = threading.Thread(target=fail, name="private-name")
        worker.start()
        worker.join(timeout=3)
        self.assertFalse(worker.is_alive())
        self.thread_hook.assert_called_once()
        try:
            fail()
        except RuntimeError as exc:
            sys.excepthook(type(exc), exc, exc.__traceback__)
            self.process_hook.assert_called_once_with(type(exc), exc, exc.__traceback__)
        self.assertEqual([line.split(" ", 1)[1] for line in self.log.read_text().splitlines()],
                         ["thread_error RuntimeError", "process_error RuntimeError"])

    def test_rotation_retains_only_one_previous_file(self):
        with patch.object(diagnostics, "_MAX_BYTES", 100):
            for _ in range(10):
                diagnostics.record("app_start")
            diagnostics.record("app_stop")
        self.assertEqual({p.name for p in self.folder.iterdir()},
                         {"diagnostics.log", "diagnostics.log.1"})
        for path in self.folder.iterdir():
            self.assertLessEqual(path.stat().st_size, 100)
            self.assertIn("app_start", path.read_text())
        self.assertTrue(self.log.read_text().endswith(" app_stop\n"))

    def test_unavailable_folder_does_not_prevent_original_hook(self):
        self.folder.mkdir(exist_ok=True)
        blocked = self.folder / "not-a-directory"
        blocked.write_text("unchanged")
        diagnostics.install(blocked)
        diagnostics.record("app_start")
        exc = OSError("private")
        sys.excepthook(OSError, exc, None)
        self.process_hook.assert_called_once_with(OSError, exc, None)
        self.assertEqual(blocked.read_text(), "unchanged")
        self.assertFalse(self.log.exists())
