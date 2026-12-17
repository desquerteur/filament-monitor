"""Activation and window lifecycle regressions. Never start the real collector."""
import ctypes
import os
import sys
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from filament_monitor import desktop


class OfflineStartupTests(unittest.TestCase):
    def test_loopback_startup_does_not_wait_for_dns(self):
        with patch("socket.getfqdn", side_effect=AssertionError("unexpected DNS lookup")), \
                patch("socket.gethostbyaddr", side_effect=AssertionError("reverse lookup")):
            with desktop.make_server(Mock(), port=0) as server:
                self.assertEqual(server.server_name, "127.0.0.1")
                self.assertEqual(server.server_port, server.server_address[1])
                self.assertGreater(server.server_port, 0)


@unittest.skipUnless(sys.platform == "win32", "Windows windowing and named events")
class LaunchTests(unittest.TestCase):
    def setUp(self):
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateEventW.restype = ctypes.c_void_p
        self.name = "Local\\Temperatursensor.Test." + uuid4().hex
        self.event = self.create(self.name)

    def create(self, name):
        handle = ctypes.c_void_p(self.kernel.CreateEventW(None, False, False, name))
        self.assertTrue(handle)
        self.addCleanup(self.kernel.CloseHandle, handle)
        return handle

    def test_owner_without_window_reports_instead_of_silent_return(self):
        with patch.object(desktop, "ACTIVATE", self.name), \
                patch.object(desktop, "app_window", return_value=None), \
                patch.object(desktop, "notice") as notice, \
                patch.object(desktop.time, "sleep"), patch.object(desktop, "Store") as store:
            desktop.main()
            self.assertEqual(self.kernel.WaitForSingleObject(self.event, 0), 0)
            store.assert_not_called()
            self.assertIn("without a visible window", notice.call_args.args[0])

    def test_owner_appears_while_starting_and_signals_only_its_launcher(self):
        name = "Local\\Temperatursensor.Ready." + uuid4().hex
        ready = self.create(name)
        other = self.create("Local\\Temperatursensor.Ready." + uuid4().hex)
        with patch.dict(os.environ, TEMPERATURSENSOR_READY=name), \
                patch.object(desktop, "app_window", side_effect=[None, None, ctypes.c_void_p(42)]), \
                patch.object(desktop, "present", return_value=True), \
                patch.object(desktop.time, "sleep"), patch.object(desktop, "notice") as notice:
            desktop.activate_existing(self.event)
            notice.assert_not_called()
            self.assertEqual(self.kernel.WaitForSingleObject(ready, 0), 0)
            self.assertNotEqual(self.kernel.WaitForSingleObject(other, 0), 0)

    def test_denied_foreground_reports_fallback(self):
        with patch.object(desktop, "app_window", return_value=ctypes.c_void_p(42)), \
                patch.object(desktop, "present", return_value=False), \
                patch.object(desktop, "notice") as notice:
            desktop.activate_existing(self.event)
            self.assertIn("Alt+Tab", notice.call_args.args[0])

    def test_minimized_offscreen_window_moves_to_work_area(self):
        user = Mock()
        user.IsHungAppWindow.return_value = False
        user.IsIconic.side_effect = [True, False, False]
        user.MonitorFromRect.side_effect = [0, 1]
        user.GetForegroundWindow.return_value = 42

        def work(action, unused, pointer, flags):
            pointer._obj.right, pointer._obj.bottom = 1000, 600
            return 1

        user.SystemParametersInfoW.side_effect = work
        with patch.object(ctypes.windll, "user32", user), patch.object(desktop.time, "sleep"):
            self.assertTrue(desktop.present(ctypes.c_void_p(42)))
        self.assertEqual(user.SetWindowPos.call_args.args[2:6], (8, 8, 984, 584))

    def test_delegated_browser_ignores_child_exit_and_waits_for_matching_heartbeat(self):
        poller = desktop.Poller()
        child, user = Mock(), Mock()
        child.poll.return_value = 0
        user.IsWindow.return_value = 0
        handle = ctypes.c_void_p(42)
        calls = []

        def discover(launch=None):
            calls.append(launch)
            if len(calls) in (3, 14):
                return handle
            if len(calls) in (2, 8, 12):
                poller.window_seen.set()
            return None

        with patch.object(desktop.ctypes.windll, "user32", user), \
                patch.object(desktop, "app_window", side_effect=discover), \
                patch.object(desktop, "window_icons", return_value=[]), \
                patch.object(desktop, "present", return_value=True), \
                patch.object(desktop, "taskbar_identity"), patch.object(desktop.time, "sleep"), \
                patch.object(desktop.Path, "is_file", return_value=True), \
                patch.object(desktop.subprocess, "Popen", return_value=child) as launch:
            self.assertFalse(desktop.show_window(desktop.Path("unused"), self.event, poller=poller))
        self.assertIn("--app=http://127.0.0.1:8766/#launch-" + poller.window_id, launch.call_args.args[0])
        self.assertEqual(calls[:3], [None, poller.window_id, poller.window_id])
        self.assertEqual(len(calls), 22)
        child.terminate.assert_not_called()

    def test_slow_browser_is_still_discovered_after_shortcut_watchdog(self):
        handle, user = ctypes.c_void_p(42), Mock()
        user.IsWindow.return_value = 0
        with patch.object(desktop.ctypes.windll, "user32", user), \
                patch.object(desktop, "app_window", side_effect=[None]*4 + [handle] + [None]*8), \
                patch.object(desktop, "window_icons", return_value=[]), \
                patch.object(desktop, "present", return_value=True), \
                patch.object(desktop, "taskbar_identity"), patch.object(desktop.time, "sleep"), \
                patch.object(desktop.time, "monotonic", side_effect=[0, 24, 31, 48]), \
                patch.object(desktop.threading, "Thread") as thread, \
                patch.object(desktop.Path, "is_file", return_value=True), \
                patch.object(desktop.subprocess, "Popen"):
            self.assertFalse(desktop.show_window(desktop.Path("unused"), self.event))
            thread.return_value.start.assert_called_once()
            user.SetPropW.assert_called_once_with(handle, desktop.WINDOW_MARK, 1)

    def test_window_discovery_never_accepts_an_unmarked_plain_or_stale_title(self):
        user = Mock()
        user.GetPropW.return_value = 0
        user.GetClassNameW.side_effect = lambda h, b, n: setattr(b, "value", "Chrome_WidgetWin_1")
        user.EnumWindows.side_effect = lambda visit, data: visit(42, data)
        with patch.object(desktop.ctypes.windll, "user32", user):
            for title in ("Temperatursensor", "Temperatursensor [old]"):
                user.GetWindowTextW.side_effect = lambda h, b, n: setattr(b, "value", title)
                self.assertIsNone(desktop.app_window("current"))
            title = "Temperatursensor [current] - Microsoft Edge"
            self.assertEqual(desktop.app_window("current").value, 42)
            self.assertIsNone(desktop.app_window())

    def test_browser_handoff_to_leftover_profile_cannot_exit_silently(self):
        child = Mock()
        child.poll.return_value = 0
        with patch.object(desktop, "app_window", return_value=None), \
                patch.object(desktop.subprocess, "Popen", return_value=child), \
                patch.object(desktop.Path, "is_file", return_value=True), \
                patch.object(desktop.time, "monotonic", side_effect=[1, 200]), \
                patch.object(desktop, "window_icons", return_value=[]):
            with self.assertRaisesRegex(RuntimeError, "Could not find the app window"):
                desktop.show_window(desktop.Path("unused"), self.event)
        child.terminate.assert_not_called()

    def test_first_poll_after_sleep_or_disappearing_browser(self):
        child = Mock()
        child.poll.return_value = None
        with patch.object(desktop.subprocess, "Popen", return_value=child), \
                patch.object(desktop.Path, "is_file", return_value=True), \
                patch.object(desktop, "window_icons", return_value=[]), \
                patch.object(desktop, "app_window", return_value=None), \
                patch.object(desktop.time, "monotonic", side_effect=[1, 200]):
            with self.assertRaisesRegex(RuntimeError, "Could not find the app window"):
                desktop.show_window(desktop.Path("unused"), self.event)

    def test_existing_branded_window_reused_after_backend_restart(self):
        handle = ctypes.c_void_p(42)
        user = Mock()
        user.GetWindowTextW.side_effect = lambda h, b, n: setattr(b, "value", "Temperatursensor")
        user.IsWindow.return_value = 0
        with patch.object(desktop.ctypes.windll, "user32", user), \
                patch.object(desktop, "app_window", side_effect=[handle, handle] + [None]*8), \
                patch.object(desktop, "window_icons", return_value=[]), \
                patch.object(desktop, "present", return_value=True), \
                patch.object(desktop, "taskbar_identity"), patch.object(desktop.time, "sleep"), \
                patch.object(desktop.Path, "is_file", return_value=True), \
                patch.object(desktop.subprocess, "Popen") as launch:
            self.assertFalse(desktop.show_window(desktop.Path("unused"), self.event))
            launch.assert_not_called()

    def test_missed_poll_long_pause_and_refused_close_resume_usb(self):
        handle = ctypes.c_void_p(42)
        child, user, updates = Mock(), Mock(), Mock()
        child.poll.return_value = None
        user.IsWindow.return_value = 0
        user.GetWindowTextW.side_effect = lambda h, b, n: setattr(b, "value", "Temperatursensor")
        user.GetPropW.return_value = user.PostMessageW.return_value = 1
        poller = desktop.Poller()
        updates.ready.is_set.side_effect = [True, True, True] + [False]*3
        windows = [None, handle, None, handle, handle] + [None]*8
        with patch.object(desktop.ctypes.windll, "user32", user), \
                patch.object(desktop, "app_window", side_effect=windows), \
                patch.object(desktop, "window_icons", return_value=[]), \
                patch.object(desktop, "present", return_value=True), \
                patch.object(desktop, "taskbar_identity"), patch.object(desktop.time, "sleep"), \
                patch.object(desktop.time, "monotonic", side_effect=[0, 1, 2, 7200, 7200, 7200, 7220]), \
                patch.object(desktop.Path, "is_file", return_value=True), \
                patch.object(desktop.subprocess, "Popen", return_value=child):
            self.assertFalse(desktop.show_window(desktop.Path("unused"), self.event, updates, poller))
            updates.abort_close.assert_called_once()
            user.PostMessageW.assert_called_once()
            self.assertFalse(poller.paused.is_set())
            self.assertTrue(poller.wake.is_set())
            child.terminate.assert_not_called()
