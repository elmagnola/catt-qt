from pathlib import Path
import signal
import subprocess
import threading
import unittest
from unittest import mock

from cattqt.relay.media import probe_media
from cattqt.relay.session import CastSession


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


if __name__ == "__main__":
    unittest.main()
