"""Targeted tests for integrated relay routing."""

import subprocess
import sys
import unittest
from unittest import mock

from cattqt import transcode


def relay_settings(**overrides):
    settings = {
        "transcode_mode": "progressive",
        "transcode_encoder": "auto",
        "transcode_segment_duration": 1.5,
        "transcode_extra_args": [],
        "relay_verbose": False,
        "live_segment_duration": 1.0,
        "live_window_size": 4,
    }
    settings.update(overrides)
    return settings


class TranscodeTests(unittest.TestCase):
    @mock.patch("cattqt.transcode.subprocess.run")
    def test_probe_video_codec(self, run):
        run.return_value = subprocess.CompletedProcess(
            [], 0, stdout='{"streams": [{"codec_name": "hevc"}]}', stderr=""
        )
        self.assertEqual(transcode.probe_video_codec("/video.mkv"), "hevc")

    @mock.patch("cattqt.transcode.subprocess.run")
    def test_audio_only_probe_returns_none(self, run):
        run.return_value = subprocess.CompletedProcess(
            [], 0, stdout='{"streams": []}', stderr=""
        )
        self.assertIsNone(transcode.probe_video_codec("/audio.mp3"))

    def test_relay_arguments_use_internal_module_and_preserve_source(self):
        settings = relay_settings(transcode_extra_args=["--quality", "22"])
        arguments = transcode.relay_arguments(
            "/media/a file.mkv", "192.0.2.7", settings,
            title="A title", verbose=True,
        )
        self.assertEqual(
            arguments[:5],
            [sys.executable, "-m", "cattqt.relay", "--verbose", "file"],
        )
        self.assertIn("/media/a file.mkv", arguments)
        self.assertEqual(arguments[arguments.index("--device") + 1], "192.0.2.7")
        self.assertEqual(arguments[arguments.index("--title") + 1], "A title")

    def test_portal_arguments_select_pipewire_and_capture_options(self):
        arguments = transcode.portal_arguments(
            "192.0.2.7", relay_settings(), title="Desktop", fps=60,
            audio_source="alsa_output.test.monitor", restore_portal=True,
        )
        self.assertEqual(arguments[3], "live")
        self.assertEqual(arguments[arguments.index("-w") + 1], "portal")
        self.assertEqual(arguments[arguments.index("-f") + 1], "60")
        self.assertEqual(
            arguments[arguments.index("-a") + 1], "alsa_output.test.monitor"
        )
        self.assertEqual(
            arguments[arguments.index("-restore-portal-session") + 1], "yes"
        )
        self.assertEqual(arguments[arguments.index("-keyint") + 1], "1.0")
        self.assertEqual(
            arguments[arguments.index("--connect-timeout") + 1], "3.0"
        )

    def test_invalid_extra_args_are_reported_cleanly(self):
        settings = relay_settings(transcode_extra_args="--quality 20")
        with self.assertRaises(RuntimeError):
            transcode.relay_arguments("/video.mkv", "192.0.2.7", settings)

    def test_initial_seek_automatically_uses_seekable_vod(self):
        arguments = transcode.relay_arguments(
            "/video.mkv", "192.0.2.7", relay_settings(), seek_to=10
        )
        self.assertEqual(arguments[arguments.index("--mode") + 1], "vod")
        self.assertEqual(arguments[arguments.index("--seek-to") + 1], "10")


if __name__ == "__main__":
    unittest.main()
