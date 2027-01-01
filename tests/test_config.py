"""Targeted tests for the settings persistence path."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cattqt import config


class SaveLoadTests(unittest.TestCase):
    def setUp(self):
        tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_dir.cleanup)
        self._dir = Path(tmp_dir.name)
        for name, value in (
            ("CONFIG_DIR", self._dir),
            ("CONFIG_FILE", self._dir / "settings.json"),
        ):
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_load_writes_defaults_when_missing(self):
        settings = config.load()
        self.assertEqual(settings["known_hosts"], [])
        self.assertTrue(config.CONFIG_FILE.exists())

    def test_save_then_load_roundtrip_keeps_extra_keys(self):
        settings = config.load()
        settings["known_hosts"].append("192.168.0.6")
        settings["hand_edited"] = True
        config.save(settings)
        self.assertFalse((self._dir / "settings.json.tmp").exists())
        reloaded = config.load()
        self.assertEqual(reloaded["known_hosts"], ["192.168.0.6"])
        self.assertTrue(reloaded["hand_edited"])

    def test_save_replaces_existing_file_atomically(self):
        config.save({"known_hosts": ["a"], "window_width": 1})
        config.save({"known_hosts": ["b"], "window_width": 2})
        saved = json.loads(config.CONFIG_FILE.read_text())
        self.assertEqual(saved["window_width"], 2)

    def test_non_object_settings_fall_back_to_defaults(self):
        config.CONFIG_FILE.write_text("null")
        settings = config.load()
        self.assertEqual(settings["transcode_buffer_seconds"], 30)
        self.assertEqual(settings["known_hosts"], [])


if __name__ == "__main__":
    unittest.main()