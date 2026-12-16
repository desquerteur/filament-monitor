"""Stable Windows release selection, cancellation and signature gating."""
import json
from pathlib import Path
import tempfile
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
                patch.object(updates.subprocess, "run", side_effect=error) as verify, \
                patch.object(self.app.cancel, "wait", return_value=True):
            self.app._run(self.app.cancel)
            self.assertTrue(verify.call_args.kwargs["check"])

    def test_failed_signature_is_not_executed(self):
        self.stage(OSError())
        self.assertEqual(self.app.state, "unavailable")
        self.assertFalse(list(self.app.cache.iterdir()))
        with patch.object(updates.subprocess, "Popen") as run:
            self.app.finish()
            run.assert_not_called()

    def test_disabled_persists_and_discards_staged_payload(self):
        self.stage()
        self.app.set_enabled(False)
        self.assertFalse(list(self.app.cache.iterdir()))
        app = updates.Updates(self.root, self.root)
        with patch.object(updates.threading, "Thread") as thread:
            app.start()
            self.assertEqual("off", app.state)
            thread.assert_not_called()
            app.set_enabled(True)
            thread.assert_called_once()
            self.assertFalse(app.off.exists())

    def test_stage_and_handoff_only_on_close(self):
        with patch.object(updates.subprocess, "Popen") as run:
            self.stage()
            self.assertEqual(self.app.status["target"], "1.0.10")
            run.assert_not_called()
            self.app.finish()
            args = run.call_args.args[0]
            self.assertEqual(args[0].name, "Update.exe")
            self.assertEqual(args[1], "1.0.10")
            self.assertEqual(args[3], str(updates.os.getpid()))

    def test_cancellation_during_fetch(self):
        def stop(url, limit):
            self.app.set_enabled(False)
            return json.dumps(release())
        with patch.object(updates, "fetch", side_effect=stop), patch.object(updates.subprocess, "run") as run:
            self.app._run(self.app.cancel)
            run.assert_not_called()
            self.assertIsNone(self.app.pending)
            self.assertEqual(self.app.state, "off")
