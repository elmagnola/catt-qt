"""Targeted tests for input routes and bounded relay logging."""

import copy
import unittest
from unittest import mock

from PySide6.QtCore import QObject, Signal

from cattqt import config
from cattqt.castmanager import CastManager


class FakeFetcher(QObject):
    imageReady = Signal(object, object)


class CastManagerTests(unittest.TestCase):
    def setUp(self):
        self.settings = copy.deepcopy(config.DEFAULTS)
        self.settings["relay_log_lines"] = 100
        self.save_patch = mock.patch("cattqt.castmanager.config.save")
        self.save_patch.start()
        self.addCleanup(self.save_patch.stop)
        self.manager = CastManager(self.settings, FakeFetcher())
        self.addCleanup(self.manager.shutdown)

    def test_cast_mode_selects_file_url_or_portal_route(self):
        device = mock.Mock()
        self.manager._devices = [device]
        self.manager.sourceText = "/media/file.mkv"

        self.manager.castMode = 0
        self.manager.cast()
        device.cast.assert_called_once()
        self.assertEqual(device.cast.call_args.args[0], "/media/file.mkv")

        self.manager.castMode = 1
        self.manager.cast()
        self.assertEqual(device.cast.call_count, 2)

        self.manager.castMode = 2
        self.manager.cast()
        device.castSite.assert_called_once_with("/media/file.mkv")

        self.manager.castMode = 3
        self.manager.cast()
        device.castLive.assert_called_once()
        options = device.castLive.call_args.args[0]
        self.assertEqual(options["live_fps"], self.settings["live_fps"])
        self.assertIn("verbose", options)

    def test_rescan_preserves_active_cast_devices(self):
        device = mock.Mock()
        device.deviceId = "active-device"
        device.has_running_process.return_value = True
        self.manager._devices = [device]
        self.manager._apply_devices([], replace=True)
        self.assertEqual(self.manager._devices, [device])
        device.close.assert_not_called()

    def test_relay_buffer_setting_is_validated_and_persisted(self):
        self.manager.relayBufferSeconds = 45
        self.assertEqual(self.manager.relayBufferSeconds, 45)
        self.assertEqual(self.settings["transcode_buffer_seconds"], 45)
        self.settings["transcode_buffer_seconds"] = 45
        self.manager.relayBufferSeconds = 1
        self.assertEqual(self.manager.relayBufferSeconds, 30)
        self.manager.relayBufferSeconds = 120
        self.assertEqual(self.manager.relayBufferSeconds, 60)
        self.manager.relayBufferSeconds = 0
        self.assertEqual(self.manager.relayBufferSeconds, 0)

    def test_browse_media_file_requests_picker(self):
        requests = []
        self.manager.browseRequested.connect(lambda: requests.append(True))
        self.manager.browseMediaFile()
        self.assertEqual(requests, [True])

    def test_relay_log_is_verbose_only_and_bounded(self):
        self.manager._on_relay_log("dropped\n")
        self.assertEqual(self.manager.relayLog, "")

        self.manager.relayVerbose = True
        for index in range(105):
            self.manager._on_relay_log(f"line-{index}\n")
        self.assertEqual(len(self.manager._relay_log_lines), 100)
        self.manager._flush_relay_log()
        self.assertTrue(self.manager.relayLog.startswith("line-5\n"))
        self.assertTrue(self.manager.relayLog.endswith("line-104\n"))

        self.manager.clearRelayLog()
        self.assertEqual(self.manager.relayLog, "")


if __name__ == "__main__":
    unittest.main()
