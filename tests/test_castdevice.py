"""Targeted tests for playback timing and relay process-tree cleanup."""

import signal
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from cattqt.castdevice import (
    CastDevice,
    _duration_of,
    _kill_relay_children,
    _position_of,
)


class ProcessCleanupTests(unittest.TestCase):
    @mock.patch("cattqt.castdevice.os.killpg")
    def test_timeout_fallback_kills_producer_process_groups(self, killpg):
        process = mock.Mock(pid=42)
        with mock.patch(
            "builtins.open", mock.mock_open(read_data="123 456\n")
        ):
            _kill_relay_children(process)
        self.assertEqual(
            killpg.call_args_list,
            [mock.call(123, signal.SIGKILL), mock.call(456, signal.SIGKILL)],
        )


class TrackSelectionTests(unittest.TestCase):
    def test_probe_selects_default_audio_and_requires_track_relay(self):
        device = mock.Mock()
        device._cast_request_serial = 1
        details = {
            "codec": "h264",
            "duration": 100.0,
            "audio_tracks": [
                {"id": 0, "default": False},
                {"id": 1, "default": True},
            ],
            "subtitle_tracks": [{"id": 0, "supported": True}],
        }

        CastDevice._cast_with_probe(
            device, 1, "/video.mkv", {}, "", 0, details
        )

        self.assertEqual(device._active_audio_track, 1)
        self.assertEqual(device._active_subtitle_track, -1)
        self.assertTrue(device._needs_track_relay)
        self.assertEqual(device._cast_with_codec.call_args.args[-1], "h264")

    def test_multi_track_file_uses_relay_even_when_hevc_probe_is_not_needed(self):
        device = mock.Mock()
        device._cast_request_serial = 1
        device._needs_track_relay = True
        device._settings = {
            "transcode_enabled": True,
            "transcode_codecs": ["hevc"],
            "relay_verbose": False,
        }
        device._active_audio_track = 1
        device._active_subtitle_track = -1
        device._selected_subtitle_language.return_value = "und"
        arguments = ["relay", "--mode", "progressive"]

        with mock.patch(
            "cattqt.castdevice.relay_arguments", return_value=arguments
        ) as relay_arguments:
            CastDevice._cast_with_codec(
                device, 1, "/video.mkv", False, {"transcode": False},
                "", 0, "h264",
            )

        relay_arguments.assert_called_once()
        self.assertTrue(device._track_control)
        device._start_process.assert_called_once_with(arguments, relay=True)

    def test_audio_selection_restarts_at_current_position(self):
        device = mock.Mock()
        device._track_control = True
        device._active_audio_track = 0
        device._audio_tracks = [{"id": 0}, {"id": 1}]
        device._process = object()
        device._position = 33.0
        device._restart_relay_at.return_value = True

        CastDevice.setAudioTrack(device, 1)

        self.assertEqual(device._active_audio_track, 1)
        device._restart_relay_at.assert_called_once_with(
            33.0, message="Changing audio…"
        )

    def test_embedded_subtitle_restarts_but_bitmap_track_is_rejected(self):
        device = mock.Mock()
        device._track_control = True
        device._active_subtitle_track = -1
        device._subtitle_tracks = [
            {"id": 0, "supported": True},
            {"id": 1, "supported": False},
        ]
        device._process = object()
        device._position = 33.0
        device._restart_relay_at.return_value = True

        CastDevice.setSubtitle(device, 0)
        self.assertEqual(device._active_subtitle_track, 0)
        device._restart_relay_at.assert_called_once_with(
            33.0, message="Changing subtitles…"
        )

        device._restart_relay_at.reset_mock()
        CastDevice.setSubtitle(device, 1)
        self.assertEqual(device._active_subtitle_track, 0)
        device._restart_relay_at.assert_not_called()


class PlaybackTimingTests(unittest.TestCase):
    def test_local_duration_overrides_zero_length_live_status(self):
        status = SimpleNamespace(media_custom_data={}, duration=0)
        self.assertEqual(_duration_of(status, 123.5), 123.5)
        self.assertEqual(_duration_of(status), 0.0)

    def test_relay_position_includes_source_offset(self):
        status = SimpleNamespace(adjusted_current_time=2.5, current_time=3.0)
        self.assertEqual(_position_of(status, offset=40), 42.5)
        missing = SimpleNamespace(adjusted_current_time=None, current_time=None)
        self.assertEqual(_position_of(missing, 41, offset=40), 41)
        self.assertIsNone(_position_of(missing, offset=40))

    def test_progressive_seek_restarts_relay_instead_of_receiver_seek(self):
        device = mock.Mock()
        device._live = False
        device._duration = 120.0
        device._restart_on_seek = True
        device._process = object()
        device._relay_source = "/video.mkv"

        CastDevice.seekTo(device, 42)

        self.assertEqual(device._position, 42.0)
        device._restart_progressive_relay.assert_called_once_with(42.0)
        device._run_quietly.assert_not_called()

    def test_unknown_duration_progressive_seek_is_rejected(self):
        device = mock.Mock()
        device._live = False
        device._duration = 0.0
        device._restart_on_seek = True
        device._position = 0.0

        CastDevice.seekTo(device, 12)

        device._restart_progressive_relay.assert_not_called()
        device._run_quietly.assert_not_called()
        device.positionChanged.emit.assert_not_called()

    def test_failed_relay_restart_releases_status_gate(self):
        device = mock.Mock()
        device._awaiting_relay_content = True
        device._stale_relay_content_id = "old"
        device._seek_target = 40.0
        device._restart_on_seek = True
        device._relay_offset = 40.0
        device._playing = True
        device._paused = False
        device._starting = True

        CastDevice._clear_failed_relay_seek(device)

        self.assertFalse(device._awaiting_relay_content)
        self.assertIsNone(device._stale_relay_content_id)
        self.assertIsNone(device._seek_target)
        self.assertFalse(device._restart_on_seek)
        self.assertEqual(device._relay_offset, 0.0)
        self.assertFalse(device._playing)
        self.assertFalse(device._starting)
        device._ticker.stop.assert_called_once()

    def test_direct_seek_still_allows_an_unknown_duration(self):
        device = mock.Mock()
        device._live = False
        device._duration = 0.0
        device._restart_on_seek = False

        CastDevice.seekTo(device, 12)

        device._run_quietly.assert_called_once()
        send_seek = device._run_quietly.call_args.args[0]
        send_seek()
        device._cast.media_controller.seek.assert_called_once_with(12.0)

    def test_stale_status_does_not_overwrite_optimistic_seek(self):
        device = mock.Mock()
        device._relay_offset = 0.0
        device._seek_target = 40.0
        device._seek_target_until = time.monotonic() + 4
        device._position = 40.0
        device._duration = 120.0
        status = SimpleNamespace(adjusted_current_time=5.0, current_time=5.0)

        CastDevice._update_position(device, status)
        self.assertEqual(device._position, 40.0)

        device._seek_target_until = 0.0
        CastDevice._update_position(device, status)
        self.assertEqual(device._position, 5.0)
        self.assertIsNone(device._seek_target)


if __name__ == "__main__":
    unittest.main()
