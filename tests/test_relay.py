from pathlib import Path
import signal
import subprocess
import threading
from types import SimpleNamespace
import unittest
from unittest import mock
import uuid

from cattqt.relay.media import probe_media
from cattqt.relay.session import CastSession, connect_cast


def bare_session():
    session = CastSession.__new__(CastSession)
    session.stop_event = threading.Event()
    session.child = None
    session.cast = None
    session.server = None
    session.server_thread = None
    session.temp_directory = None
    session.playback_started = True
    session.playback_ended = False
    return session


class CleanupTests(unittest.TestCase):
    def test_signal_terminates_producer_immediately(self):
        session = bare_session()
        session.child = mock.Mock()
        with mock.patch("cattqt.relay.session.terminate_process") as terminate:
            session.request_stop(signal.SIGTERM)
        self.assertTrue(session.stop_event.is_set())
        terminate.assert_called_once_with(session.child)

    def test_natural_completion_does_not_stop_next_playback(self):
        session = bare_session()
        session.cast = mock.Mock()
        session.playback_ended = True
        session.close()
        session.cast.media_controller.stop.assert_not_called()
        session.cast.disconnect.assert_called_once()

    def test_interrupted_cleanup_terminates_producer_before_network_stop(self):
        session = bare_session()
        session.cast = mock.Mock()
        session.child = mock.Mock()
        events = []
        session.cast.media_controller.stop.side_effect = lambda: events.append("stop")
        with mock.patch(
            "cattqt.relay.session.terminate_process",
            side_effect=lambda _: events.append("terminate"),
        ):
            session.close()
        self.assertEqual(events, ["terminate", "stop"])


class ConnectionTests(unittest.TestCase):
    @mock.patch("cattqt.relay.session.pychromecast")
    def test_direct_device_lookup_remains_fast_path(self, pychromecast):
        info = SimpleNamespace(
            uuid=uuid.uuid4(), model_name="Chromecast",
            friendly_name="Living room",
        )
        pychromecast.discovery.get_device_info.return_value = info
        cast = pychromecast.get_chromecast_from_host.return_value

        self.assertIs(connect_cast("192.0.2.7", 3), cast)

        pychromecast.get_chromecasts.assert_not_called()
        cast.wait.assert_called_once_with(timeout=3)

    @mock.patch("cattqt.relay.session.pychromecast")
    def test_metadata_failure_still_connects_directly(self, pychromecast):
        pychromecast.discovery.get_device_info.return_value = None
        cast = pychromecast.get_chromecast_from_host.return_value

        self.assertIs(connect_cast("192.0.2.7", 3), cast)

        host = pychromecast.get_chromecast_from_host.call_args.args[0]
        self.assertEqual(host, ("192.0.2.7", 8009, None, None, None))
        cast.wait.assert_called_once_with(timeout=3)

    @mock.patch("cattqt.relay.session.pychromecast")
    def test_failed_direct_connection_closes_socket(self, pychromecast):
        pychromecast.discovery.get_device_info.return_value = None
        cast = pychromecast.get_chromecast_from_host.return_value
        cast.wait.side_effect = OSError("connection failed")

        with self.assertRaisesRegex(OSError, "connection failed"):
            connect_cast("192.0.2.7", 3)

        cast.disconnect.assert_called_once_with()


class TrackTests(unittest.TestCase):
    def test_play_loads_selected_webvtt_subtitle(self):
        session = bare_session()
        session.args = SimpleNamespace(
            title="Movie", subtitle_track=1, subtitle_language="eng"
        )
        session.url = "http://192.0.2.1/stream.m3u8?session=new"
        session.subtitle_url = "http://192.0.2.1/subtitle.vtt?session=new"
        session.cast = mock.Mock()
        session.cast.media_controller.status.player_state = "PLAYING"

        session.play(live=False)

        kwargs = session.cast.media_controller.play_media.call_args.kwargs
        self.assertEqual(kwargs["subtitles"], session.subtitle_url)
        self.assertEqual(kwargs["subtitles_lang"], "eng")
        self.assertEqual(kwargs["subtitles_mime"], "text/vtt")

    def test_play_activates_progressive_lookahead_after_playback_starts(self):
        session = bare_session()
        session.args = SimpleNamespace(
            title="Movie", subtitle_track=-1, subtitle_language="und"
        )
        session.url = "http://192.0.2.1/stream.m3u8?session=new"
        session.subtitle_url = None
        session.cast = mock.Mock()
        session.cast.media_controller.status.player_state = "PLAYING"
        session.server = mock.Mock()

        session.play(live=True)

        session.server.paced_playlist.activate_lookahead.assert_called_once_with()

    def test_play_with_burn_in_passes_no_subtitle_url(self):
        """When bitmap subtitles are burned into the video, no WebVTT
        URL should be sent to the Chromecast."""
        session = bare_session()
        session.args = SimpleNamespace(
            title="Movie", subtitle_track=0, subtitle_language="eng"
        )
        session.url = "http://192.0.2.1/stream.m3u8?session=new"
        session.subtitle_url = None  # Cleared by run_file for burn-in
        session.cast = mock.Mock()
        session.cast.media_controller.status.player_state = "PLAYING"

        session.play(live=False)

        kwargs = session.cast.media_controller.play_media.call_args.kwargs
        self.assertIsNone(kwargs["subtitles"])


class ProbeTests(unittest.TestCase):
    @mock.patch("cattqt.relay.media.subprocess.run")
    def test_zero_frame_rate_has_a_gop_sizing_fallback(self, run):
        run.return_value = subprocess.CompletedProcess(
            [], 0,
            stdout=(
                '{"streams": [{"codec_type": "video", "codec_name": "hevc",'
                ' "width": 720, "height": 1280, "r_frame_rate": "0/0"}],'
                ' "format": {"duration": "5.0"}}'
            ),
            stderr="",
        )
        info = probe_media(Path("/video.mkv"))
        self.assertEqual(info.frames_per_second, 30)

    @mock.patch("cattqt.relay.media.subprocess.run")
    def test_probe_selects_requested_audio_and_counts_subtitles(self, run):
        run.return_value = subprocess.CompletedProcess(
            [], 0,
            stdout=(
                '{"streams": ['
                '{"codec_type": "video", "codec_name": "h264",'
                ' "width": 720, "height": 480, "r_frame_rate": "30/1"},'
                '{"codec_type": "audio", "codec_name": "aac"},'
                '{"codec_type": "audio", "codec_name": "ac3"},'
                '{"codec_type": "subtitle", "codec_name": "subrip"},'
                '{"codec_type": "subtitle", "codec_name": "hdmv_pgs_subtitle"}'
                '], "format": {"duration": "10.0"}}'
            ),
            stderr="",
        )

        info = probe_media(Path("/video.mkv"), audio_index=1)

        self.assertEqual(info.audio_codec, "ac3")
        self.assertEqual(info.audio_stream_count, 2)
        self.assertEqual(
            info.subtitle_codecs, ("subrip", "hdmv_pgs_subtitle")
        )

    @mock.patch("cattqt.relay.media.subprocess.run")
    def test_probe_captures_audio_channel_count(self, run):
        run.return_value = subprocess.CompletedProcess(
            [], 0,
            stdout=(
                '{"streams": ['
                '{"codec_type": "video", "codec_name": "hevc",'
                ' "width": 1920, "height": 1080, "r_frame_rate": "24000/1001"},'
                '{"codec_type": "audio", "codec_name": "aac", "channels": 6}'
                '], "format": {"duration": "10.0"}}'
            ),
            stderr="",
        )

        info = probe_media(Path("/video.mkv"))

        self.assertEqual(info.audio_channels, 6)

    @mock.patch("cattqt.relay.media.subprocess.run")
    def test_probe_stereo_audio_channels(self, run):
        run.return_value = subprocess.CompletedProcess(
            [], 0,
            stdout=(
                '{"streams": ['
                '{"codec_type": "video", "codec_name": "hevc",'
                ' "width": 1920, "height": 1080, "r_frame_rate": "24000/1001"},'
                '{"codec_type": "audio", "codec_name": "aac", "channels": 2}'
                '], "format": {"duration": "10.0"}}'
            ),
            stderr="",
        )

        info = probe_media(Path("/video.mkv"))

        self.assertEqual(info.audio_channels, 2)


if __name__ == "__main__":
    unittest.main()
