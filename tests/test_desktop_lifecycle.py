import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import desktop_lifecycle as lifecycle


class DesktopLifecycleTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.private = self.root / "private"
        self.start_patch(patch.dict(os.environ, {
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_DATA_HOME": str(self.root / "data"),
            "XDG_RUNTIME_DIR": str(self.root / "runtime"),
            "WAYLAND_DISPLAY": "test-wayland",
        }))
        self.start_patch(patch.multiple(lifecycle, PRIVATE_DIR=self.private,
                                        SETTINGS_FILE=self.private / "settings.json"))
        self.start_patch(patch.object(lifecycle, "_checked"))
        self.popup = self.start_patch(patch.object(lifecycle.subprocess, "Popen"))

    def start_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_install_opens_startup_once_and_preserves_disabled_preference(self):
        lifecycle.install_desktop()
        lifecycle.install_desktop()
        self.popup.assert_called_once()
        self.assertEqual(self.popup.call_args.args[0][-1], "--startup")
        self.assertFalse(lifecycle.autostart_enabled())

    def test_existing_install_does_not_open_and_migrates_enabled_legacy_entry(self):
        self.private.mkdir()
        (self.private / "settings.json").write_text("{}")
        launcher = self.root / "jarvisb-start"
        launcher.write_text("exec python jarvisb.py\n")
        legacy = self.root / "config" / "autostart" / "jarvisb.desktop"
        legacy.parent.mkdir(parents=True)
        legacy.write_text(f"[Desktop Entry]\nName=Jarvis B\nExec={launcher}\n")
        lifecycle.install_desktop()
        self.popup.assert_not_called()
        self.assertTrue(lifecycle.autostart_enabled())
        self.assertIn("Hidden=true", legacy.read_text())
        lifecycle.set_autostart(False)
        lifecycle.install_desktop()
        self.assertFalse(lifecycle.autostart_enabled())

    def test_second_core_cannot_take_the_runtime_lock(self):
        with lifecycle.acquire_core_lock():
            with self.assertRaisesRegex(RuntimeError, "already running"):
                lifecycle.acquire_core_lock()
        with lifecycle.acquire_core_lock():
            pass

    def test_listening_depends_on_readiness_status(self):
        with patch.object(lifecycle, "_unit_status", return_value={
            "ActiveState": "activating", "StatusText": "",
        }):
            self.assertEqual(lifecycle.status()[0], "Starting")
        with patch.object(lifecycle, "_unit_status", return_value={
            "ActiveState": "active", "StatusText": "Listening for Hey, Lia",
        }):
            self.assertEqual(lifecycle.status()[0], "Listening")
            self.assertFalse(lifecycle.start())

    def test_autostart_without_key_opens_guided_launch(self):
        with patch("groq_key.load_key_optional", return_value=""):
            self.assertFalse(lifecycle.autostart())
        self.popup.assert_called_once()
        self.assertEqual(self.popup.call_args.args[0][-1], "--launch")

    def test_autostart_with_key_starts_service(self):
        with patch("groq_key.load_key_optional", return_value="valid-key"):
            with patch.object(lifecycle, "start", return_value=True) as start:
                self.assertTrue(lifecycle.autostart())
        start.assert_called_once_with()
