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

    @mock.patch("cattqt.castdevice.run_async")
    def test_prepare_for_new_cast_stops_chromecast_after_direct_cast(self, run_async):
        """Switching from a direct catt cast (e.g. YouTube URL) must stop
        and quit the Chromecast receiver app before the next cast."""
        device = mock.Mock()
        device._process_is_relay = False
        device._process = object()

        CastDevice._prepare_for_new_cast(device)

        device.kill_process.assert_called_once()
        device._stop_chromecast.assert_called_once()

    @mock.patch("cattqt.castdevice.run_async")
    def test_prepare_for_new_cast_skips_chromecast_stop_after_relay(self, run_async):
        """Relay casts clean up the Chromecast themselves via
        CastSession.close(); don't double-stop."""
        device = mock.Mock()
        device._process_is_relay = True
        device._process = object()

        CastDevice._prepare_for_new_cast(device)

        device.kill_process.assert_called_once()
        device._stop_chromecast.assert_not_called()

    @mock.patch("cattqt.castdevice.run_async")
    def test_prepare_for_new_cast_with_no_process_is_noop(self, run_async):
        device = mock.Mock()
        device._process_is_relay = False
        device._process = None

        CastDevice._prepare_for_new_cast(device)

        device.kill_process.assert_called_once()
        device._stop_chromecast.assert_not_called()

    def test_stop_chromecast_sends_stop_and_quit_app(self):
        """The Chromecast reset must both stop media and quit the receiver
        app so the idle screen doesn't block the next cast."""
        device = mock.Mock()
        cast = mock.Mock()
        device._cast = cast

        # Capture the function passed to run_async and call it directly
        captured = {}
        def fake_run_async(fn, on_success, on_error):
            captured['fn'] = fn
        with mock.patch("cattqt.castdevice.run_async", side_effect=fake_run_async):
            CastDevice._stop_chromecast(device)

        captured['fn']()
        cast.media_controller.stop.assert_called_once()
        cast.quit_app.assert_called_once()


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

    def test_embedded_subtitle_restarts_and_bitmap_track_is_accepted(self):
        device = mock.Mock()
        device._track_control = True
        device._active_subtitle_track = -1
        device._subtitle_tracks = [
            {"id": 0, "supported": True, "burn_in": False},
            {"id": 1, "supported": True, "burn_in": True},
        ]
        device._process = object()
        device._position = 33.0
        device._restart_relay_at.return_value = True

        CastDevice.setSubtitle(device, 0)
        self.assertEqual(device._active_subtitle_track, 0)
        device._restart_relay_at.assert_called_once_with(
            33.0, message="Changing subtitles…"
        )

        # Bitmap (PGS) tracks are now selectable via burn-in
        device._restart_relay_at.reset_mock()
        CastDevice.setSubtitle(device, 1)
        self.assertEqual(device._active_subtitle_track, 1)
        device._restart_relay_at.assert_called_once_with(
            33.0, message="Changing subtitles…"
        )

    def test_empty_chromecast_status_does_not_wipe_probed_subtitle_tracks(self):
        """Direct catt casts report empty subtitle lists; don't let that
        erase the ffprobe results that populated _subtitle_tracks."""
        device = mock.Mock()
        device._track_control = False
        device._awaiting_relay_content = False
        device._subtitle_tracks = [
            {"id": 0, "name": "English", "supported": True},
            {"id": 1, "name": "Japanese", "supported": True},
        ]
        device._active_subtitle_track = -1
        device._local_duration = 100.0
        device._finite_source = True
        device._live = False
        device._starting = False
        device._pending_seek = None
        device._media_key = None
        device._finish_handled_key = None
        device._relay_offset = 0.0
        device._seek_target = None
        device._position = 0.0
        device._duration = 100.0
        device._playing = True
        device._paused = False
        device._title = "Test"
        device._artist = ""
        device._album = ""

        status = SimpleNamespace(
            player_state="PLAYING",
            stream_type="BUFFERED",
            title="Test",
            artist=None,
            album_name=None,
            media_custom_data={},
            duration=100.0,
            adjusted_current_time=0.0,
            current_time=0.0,
            content_id="test",
            images=[],
            idle_reason=None,
            subtitle_tracks=[],  # Chromecast reports nothing
            current_subtitle_tracks=[],
        )

        CastDevice._on_media_status(device, status)

        # Probed tracks must survive the empty Chromecast status
        self.assertEqual(len(device._subtitle_tracks), 2)

    def test_chromecast_tracks_replace_probe_when_receiver_reports_them(self):
        """When the Chromecast does report tracks (e.g. remote URL cast),
        those take precedence over stale local data."""
        device = mock.Mock()
        device._track_control = False
        device._awaiting_relay_content = False
        device._subtitle_tracks = [
            {"id": 0, "name": "Local probe track", "supported": True},
        ]
        device._active_subtitle_track = -1
        device._local_duration = 0.0
        device._finite_source = False
        device._live = False
        device._starting = False
        device._pending_seek = None
        device._media_key = None
        device._finish_handled_key = None
        device._relay_offset = 0.0
        device._seek_target = None
        device._position = 0.0
        device._duration = 0.0
        device._playing = True
        device._paused = False
        device._title = "Test"
        device._artist = ""
        device._album = ""

        status = SimpleNamespace(
            player_state="PLAYING",
            stream_type="BUFFERED",
            title="Test",
            artist=None,
            album_name=None,
            media_custom_data={},
            duration=0.0,
            adjusted_current_time=0.0,
            current_time=0.0,
            content_id="test",
            images=[],
            idle_reason=None,
            subtitle_tracks=[
                {"type": "TEXT", "trackId": 5, "name": "Receiver English"},
            ],
            current_subtitle_tracks=[5],
        )

        CastDevice._on_media_status(device, status)

        self.assertEqual(len(device._subtitle_tracks), 1)
        self.assertEqual(device._subtitle_tracks[0]["id"], 5)
        self.assertEqual(device._subtitle_tracks[0]["name"], "Receiver English")
        self.assertEqual(device._active_subtitle_track, 5)

    def test_probe_with_any_subtitle_tracks_requires_relay(self):
        """Even bitmap-only subtitle tracks should trigger the relay so
        they can be burned into the video during transcoding."""
        device = mock.Mock()
        device._cast_request_serial = 1
        details = {
            "codec": "h264",
            "duration": 100.0,
            "audio_tracks": [{"id": 0, "default": True}],
            "subtitle_tracks": [
                {"id": 0, "supported": True, "burn_in": True, "codec": "hdmv_pgs_subtitle"},
            ],
        }

        CastDevice._cast_with_probe(
            device, 1, "/video.mkv", {}, "", 0, details
        )

        self.assertTrue(device._needs_track_relay)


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

    def test_non_finite_position_is_rejected(self):
        for position in (float("nan"), float("inf")):
            device = mock.Mock()
            device._live = False
            device._restart_on_seek = False
            CastDevice.seekTo(device, position)
            device.positionChanged.emit.assert_not_called()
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

    def test_error_idle_reason_does_not_auto_advance(self):
        """When the Chromecast fails to play a stream (ERROR), don't skip
        to the next file — surface the error instead."""
        device = mock.Mock()
        device._starting = False
        device._awaiting_relay_content = False
        device._track_control = True
        device._finite_source = True
        device._live = False
        device._local_duration = 100.0
        device._duration = 100.0
        device._position = 0.0
        device._relay_offset = 0.0
        device._seek_target = None
        device._pending_seek = None
        device._media_key = None
        device._finish_handled_key = None
        device._playing = False
        device._paused = False
        device._title = "Broken File"
        device._artist = ""
        device._album = ""
        device._subtitle_tracks = []
        device._active_subtitle_track = -1

        status = SimpleNamespace(
            player_state="IDLE",
            stream_type="BUFFERED",
            title="Broken File",
            artist=None,
            album_name=None,
            media_custom_data={},
            duration=100.0,
            adjusted_current_time=0.0,
            current_time=0.0,
            content_id="broken",
            images=[],
            idle_reason="ERROR",
            subtitle_tracks=[],
            current_subtitle_tracks=[],
        )

        CastDevice._on_media_status(device, status)

        device._on_playback_finished.assert_not_called()
        device._set_message.assert_called()
        message = device._set_message.call_args.args[0]
        self.assertIn("could not play", message)

    def test_finished_idle_reason_still_auto_advances(self):
        """Natural completion (FINISHED) must still advance the playlist."""
        device = mock.Mock()
        device._starting = False
        device._awaiting_relay_content = False
        device._track_control = True
        device._finite_source = True
        device._live = False
        device._local_duration = 100.0
        device._duration = 100.0
        device._position = 100.0
        device._relay_offset = 0.0
        device._seek_target = None
        device._pending_seek = None
        device._media_key = None
        device._finish_handled_key = None
        device._playing = False
        device._paused = False
        device._title = "Done File"
        device._artist = ""
        device._album = ""
        device._subtitle_tracks = []
        device._active_subtitle_track = -1
        device._local_directory = "/media"
        device._local_filename = "done.mkv"

        status = SimpleNamespace(
            player_state="IDLE",
            stream_type="BUFFERED",
            title="Done File",
            artist=None,
            album_name=None,
            media_custom_data={},
            duration=100.0,
            adjusted_current_time=100.0,
            current_time=100.0,
            content_id="done",
            images=[],
            idle_reason="FINISHED",
            subtitle_tracks=[],
            current_subtitle_tracks=[],
        )

        CastDevice._on_media_status(device, status)

        device._on_playback_finished.assert_called_once()


if __name__ == "__main__":
    unittest.main()
