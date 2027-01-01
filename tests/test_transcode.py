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
            [], 0,
            stdout='{"streams": [{"codec_type": "video", "codec_name": "hevc"}]}',
            stderr="",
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
        self.assertEqual(arguments[arguments.index("--buffer-segments") + 1], "4")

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

    def test_relay_arguments_include_configured_buffer_size(self):
        arguments = transcode.relay_arguments(
            "/video.mkv", "192.0.2.7",
            relay_settings(transcode_buffer_segments=7),
        )
        self.assertEqual(arguments[arguments.index("--buffer-segments") + 1], "7")

    def test_default_read_ahead_is_30_seconds(self):
        arguments = transcode.relay_arguments(
            "/video.mkv", "192.0.2.7",
            relay_settings(transcode_buffer_seconds=30),
        )
        self.assertEqual(arguments[arguments.index("--buffer-segments") + 1], "20")

        arguments = transcode.relay_arguments(
            "/video.mkv", "192.0.2.7",
            relay_settings(transcode_buffer_seconds=60),
        )
        self.assertEqual(arguments[arguments.index("--buffer-segments") + 1], "40")

    def test_zero_and_invalid_read_ahead_settings(self):
        arguments = transcode.relay_arguments(
            "/video.mkv", "192.0.2.7",
            relay_settings(transcode_buffer_seconds=0),
        )
        self.assertEqual(arguments[arguments.index("--buffer-segments") + 1], "4")

        for value in (1, 61, -1, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                transcode.relay_arguments(
                    "/video.mkv", "192.0.2.7",
                    relay_settings(transcode_buffer_seconds=value),
                )

    def test_legacy_segment_count_takes_precedence(self):
        arguments = transcode.relay_arguments(
            "/video.mkv", "192.0.2.7",
            relay_settings(
                transcode_buffer_seconds=60, transcode_buffer_segments=12,
            ),
        )
        self.assertEqual(arguments[arguments.index("--buffer-segments") + 1], "12")

    def test_invalid_buffer_size_is_rejected(self):
        with self.assertRaises(RuntimeError):
            transcode.relay_arguments(
                "/video.mkv", "192.0.2.7",
                relay_settings(transcode_buffer_segments=0),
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

    @mock.patch("cattqt.transcode.subprocess.run")
    def test_probe_returns_codec_and_format_duration(self, run):
        run.return_value = subprocess.CompletedProcess(
            [], 0,
            stdout='{"streams": [{"codec_type": "video", "codec_name": "h264"}], '
                   '"format": {"duration": "42.5"}}',
            stderr="",
        )
        self.assertEqual(
            transcode.probe_video_codec_and_duration("/video.mkv"),
            ("h264", 42.5),
        )

    @mock.patch("cattqt.transcode.subprocess.run")
    def test_probe_audio_only_without_duration_is_none_zero(self, run):
        run.return_value = subprocess.CompletedProcess(
            [], 0,
            stdout='{"streams": [], "format": {"duration": "N/A"}}',
            stderr="",
        )
        self.assertEqual(
            transcode.probe_video_codec_and_duration("/audio.mp3"),
            (None, 0.0),
        )

    @mock.patch("cattqt.transcode.subprocess.run")
    def test_probe_source_details_lists_audio_and_subtitle_tracks(self, run):
        run.return_value = subprocess.CompletedProcess(
            [], 0,
            stdout=(
                '{"streams": ['
                '{"codec_type": "video", "codec_name": "hevc"},'
                '{"codec_type": "audio", "codec_name": "aac",'
                ' "tags": {"language": "eng"}, "disposition": {"default": 0}},'
                '{"codec_type": "audio", "codec_name": "ac3",'
                ' "tags": {"language": "jpn", "title": "Director commentary"},'
                ' "disposition": {"default": 1}},'
                '{"codec_type": "subtitle", "codec_name": "subrip",'
                ' "tags": {"language": "eng"}},'
                '{"codec_type": "subtitle", "codec_name": "hdmv_pgs_subtitle"}'
                '], "format": {"duration": "42.5"}}'
            ),
            stderr="",
        )

        details = transcode.probe_source_details("/video.mkv")

        self.assertEqual(details["codec"], "hevc")
        self.assertEqual(details["duration"], 42.5)
        self.assertEqual([track["id"] for track in details["audio_tracks"]], [0, 1])
        self.assertTrue(details["audio_tracks"][1]["default"])
        self.assertIn("Director commentary", details["audio_tracks"][1]["name"])
        self.assertTrue(details["subtitle_tracks"][0]["supported"])
        self.assertFalse(details["subtitle_tracks"][0]["burn_in"])
        self.assertTrue(details["subtitle_tracks"][1]["supported"])
        self.assertTrue(details["subtitle_tracks"][1]["burn_in"])

    def test_relay_arguments_include_track_selection(self):
        arguments = transcode.relay_arguments(
            "/video.mkv", "192.0.2.7", relay_settings(),
            audio_track=1, subtitle_track=2, subtitle_language="eng",
        )
        self.assertEqual(arguments[arguments.index("--audio-track") + 1], "1")
        self.assertEqual(arguments[arguments.index("--subtitle-track") + 1], "2")
        self.assertEqual(
            arguments[arguments.index("--subtitle-language") + 1], "eng"
        )

    def test_start_at_preserves_progressive_mode_without_seek_to(self):
        arguments = transcode.relay_arguments(
            "/video.mkv", "192.0.2.7", relay_settings(), start_at=12
        )
        self.assertEqual(arguments[arguments.index("--mode") + 1], "progressive")
        self.assertEqual(arguments[arguments.index("--start-at") + 1], "12")
        self.assertNotIn("--seek-to", arguments)

    def test_start_at_requires_progressive_mode(self):
        settings = relay_settings(transcode_mode="vod")
        with self.assertRaises(RuntimeError):
            transcode.relay_arguments(
                "/video.mkv", "192.0.2.7", settings, start_at=12
            )

    def test_non_finite_seek_positions_are_rejected(self):
        with self.assertRaises(RuntimeError):
            transcode.relay_arguments(
                "/video.mkv", "192.0.2.7", relay_settings(), start_at=float("nan")
            )
        with self.assertRaises(RuntimeError):
            transcode.relay_arguments(
                "/video.mkv", "192.0.2.7", relay_settings(), seek_to=float("inf")
            )


if __name__ == "__main__":
    unittest.main()
