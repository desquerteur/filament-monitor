"""Stable Windows release selection, cancellation and signature gating."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from filament_monitor import updates


def release(version="1.0.10"):
    base = f"https://github.com/{updates.REPO}/releases/download/v{version}/"
    name = f"Temperatursensor-{version}-x64-Setup.exe"
    return {"draft": False, "prerelease": False, "tag_name": "v" + version,
            "assets": [{"name": n, "browser_download_url": base + n, "size": 64}
                       for n in (name, name + ".sig")]}


class UpdateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "VERSION").write_text("1.0.6")
        (self.root / "Update.exe").write_bytes(b"fixture")
        self.app = updates.Updates(self.root, self.root)
        self.addCleanup(self.app.finish)

    def test_numeric_only_newer_stable(self):
        for version in ("1.0.5", "1.0.6", "0.99.99"):
            self.assertIsNone(updates.candidate("1.0.6", release(version)))
        self.assertEqual(updates.candidate("1.0.6", release())[0], "1.0.10")
        for version in ("1.0.7-rc", "1.0", "1.00.7", "../7.0.1", "2.0.0\n"):
            with self.assertRaises(ValueError):
                updates.candidate("1.0.6", release(version))

    def test_bad_release(self):
        for changes in ({"draft": True}, {"prerelease": True}, {"assets": release()["assets"][:1]},
                        {"assets": release()["assets"] * 2}):
            with self.assertRaises(ValueError):
                updates.candidate("1.0.6", {**release(), **changes})
        for change in ({"browser_download_url": "https://example.org/setup"}, {"size": 70 << 20}):
            item = release()
            item["assets"][0].update(change)
            with self.assertRaises(ValueError):
                updates.candidate("1.0.6", item)
        for url in ("http://release-assets.githubusercontent.com/a", "https://example.org/a"):
            with self.assertRaises(ValueError):
                updates.ReleaseRedirect().redirect_request(None, None, 302, "", {}, url)

    def stage(self, error=None):
        with patch.object(updates, "fetch", side_effect=[json.dumps(release()), b"S"*64, b"setup"]), \
                patch.object(updates.subprocess, "run", side_effect=error) as verify:
            self.app._install()
            self.assertTrue(verify.call_args.kwargs["check"])

    def test_notice_only_reads_metadata_and_normal_close_does_nothing(self):
        with patch.object(updates, "fetch", return_value=json.dumps(release())) as fetch, \
                patch.object(updates.subprocess, "Popen") as run:
            self.app._notice(0)
            fetch.assert_called_once_with(updates.LATEST, 1 << 20)
            self.assertEqual(self.app.timer.interval, 86400)
            self.assertEqual(self.app.status["target"], "1.0.10")
            self.assertEqual(self.app.state, "available")
            self.assertFalse(self.app.cache.exists())
            self.app.finish()
            run.assert_not_called()

    def test_failed_signature_is_not_executed(self):
        self.stage(OSError())
        self.assertEqual(self.app.state, "failed")
        self.assertFalse(list(self.app.cache.iterdir()))
        with patch.object(updates.subprocess, "Popen") as run:
            self.app.finish(handoff=True)
            run.assert_not_called()

    def test_disabled_persists_but_manual_update_works(self):
        self.app.set_enabled(False)
        app = updates.Updates(self.root, self.root)
        self.addCleanup(app.finish)
        with patch.object(updates, "fetch", side_effect=[json.dumps(release()), b"S"*64, b"setup"]) as fetch, \
                patch.object(updates.subprocess, "run"):
            app.start()
            self.assertEqual("off", app.state)
            fetch.assert_not_called()
            self.assertTrue(app.request_install())
            self.assertTrue(app.ready.wait(3))
            self.assertFalse(app.request_install())
            self.assertFalse(app.set_enabled(True))
            self.assertEqual(app.status["state"], "installing")
            self.assertFalse(app.status["enabled"])
            self.assertTrue(app.off.exists())

    def test_ordinary_close_discards_even_a_verified_stage(self):
        self.stage()
        with patch.object(updates.subprocess, "Popen") as run:
            self.app.finish()
            run.assert_not_called()
        self.assertFalse(list(self.app.cache.iterdir()))

    def test_explicit_handoff_and_reopen_result(self):
        self.stage()
        with patch.object(updates.subprocess, "Popen") as run:
            self.app.finish(handoff=True)
            args = run.call_args.args[0]
            self.assertEqual(args[0].name, "Update.exe")
            self.assertEqual(args[1], "1.0.10")
            self.assertEqual(args[3], str(updates.os.getpid()))
        failed = updates.Updates(self.root, self.root)
        self.assertTrue(failed.status["install_failed"])
        self.assertIsNone(failed.status["installed"])
        (self.root / "VERSION").write_text("1.0.10")
        installed = updates.Updates(self.root, self.root)
        self.assertEqual(installed.status["installed"], "1.0.10")
        self.assertFalse(installed.status["install_failed"])
        self.assertFalse(installed.receipt.exists())

    def test_legacy_upgrade_reports_installed(self):
        (self.root / "UPGRADED").touch()
        self.assertEqual(updates.Updates(self.root, self.root).status["installed"], "1.0.6")

    def test_offline_retry_current_and_no_background_download(self):
        with patch.object(updates, "fetch", side_effect=[OSError(), OSError(), json.dumps(release("1.0.6"))]) as io:
            self.app._notice(0)
            self.assertEqual(self.app.state, "unavailable")
            self.app._install()
            self.assertEqual(self.app.state, "failed")
            self.app._install()
            self.assertEqual(self.app.state, "current")
            self.assertTrue(all(call.args[0] == updates.LATEST for call in io.call_args_list))

    def test_manual_supersedes_stale_metadata_and_coalesces_clicks(self):
        started, resume = threading.Event(), threading.Event()

        def slow(url, limit):
            started.set()
            resume.wait(3)
            return json.dumps(release())

        with patch.object(updates, "fetch", side_effect=slow) as fetch:
            self.assertTrue(self.app.request_install())
            self.assertTrue(started.wait(2))
            self.assertFalse(self.app.request_install())
            self.app._notice(0)
            self.app.finish()
            resume.set()
            fetch.assert_called_once()
            self.assertFalse(self.app.ready.is_set())

    def test_notice_disabled_during_fetch(self):
        def stop(url, limit):
            self.app.set_enabled(False)
            return json.dumps(release())
        with patch.object(updates, "fetch", side_effect=stop) as fetch:
            self.app._notice(0)
            fetch.assert_called_once()
            self.assertIsNone(self.app.pending)
            self.assertEqual(self.app.state, "off")
