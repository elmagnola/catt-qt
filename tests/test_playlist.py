from pathlib import Path
import unittest

from cattqt.relay.http import PacedPlaylist, segment_uris
from cattqt.relay.media import (
    MediaInfo,
    build_ffmpeg_command,
    build_subtitle_command,
)
from cattqt.relay.session import select_encoder


PLAYLIST = """#EXTM3U
#EXT-X-VERSION:3
#EXT-X-TARGETDURATION:1
#EXT-X-MEDIA-SEQUENCE:0
#EXT-X-PLAYLIST-TYPE:EVENT
#EXTINF:1.0,
segment-00000.ts
#EXTINF:1.0,
segment-00001.ts
#EXTINF:1.0,
segment-00002.ts
#EXT-X-ENDLIST
"""


class PacedPlaylistTests(unittest.TestCase):
    def test_playlist_starts_at_zero_and_advances_on_segment_requests(self):
        paced = PacedPlaylist()
        first = paced.render(PLAYLIST)
        self.assertEqual(segment_uris(first), ["segment-00000.ts"])
        self.assertNotIn("#EXT-X-ENDLIST", first)
        self.assertEqual(segment_uris(paced.render(PLAYLIST)), ["segment-00000.ts"])

        paced.note_segment_request(PLAYLIST, "segment-00000.ts")
        self.assertEqual(
            segment_uris(paced.render(PLAYLIST)),
            ["segment-00000.ts", "segment-00001.ts"],
        )
        paced.note_segment_request(PLAYLIST, "segment-00001.ts")
        final = paced.render(PLAYLIST)
        self.assertEqual(len(segment_uris(final)), 3)
        self.assertIn("#EXT-X-ENDLIST", final)


class MediaCommandTests(unittest.TestCase):
    def setUp(self):
        self.info = MediaInfo("hevc", "aac", 1920, 1080, 30, 10)

    def test_auto_copies_h264_and_uses_vaapi_for_hevc(self):
        self.assertEqual(select_encoder("auto", "h264", "/missing"), "copy")
        self.assertEqual(select_encoder("auto", "hevc", "/missing"), "libx264")

    def test_hevc_command_uses_hardware_h264_and_copies_aac(self):
        command = build_ffmpeg_command(
            Path("/source.mkv"), Path("/output"), self.info, mode="progressive",
            segment_duration=2, encoder="vaapi",
            vaapi_device="/dev/dri/renderD128", quality=20,
        )
        self.assertIn("h264_vaapi", command)
        self.assertIn("scale_vaapi=format=nv12", command)
        self.assertEqual(command[command.index("-c:a") + 1], "copy")
        self.assertEqual(command[command.index("-g") + 1], "60")

    def test_selected_audio_stream_is_mapped(self):
        command = build_ffmpeg_command(
            Path("/source.mkv"), Path("/output"), self.info, mode="progressive",
            segment_duration=2, encoder="vaapi",
            vaapi_device="/dev/dri/renderD128", quality=20, audio_index=1,
        )
        self.assertIn("0:a:1?", command)

    def test_subtitle_command_extracts_selected_text_stream(self):
        command = build_subtitle_command(
            Path("/source.mkv"), Path("/output/subtitle.vtt"), 2
        )
        self.assertIn("0:s:2", command)
        self.assertEqual(command[command.index("-c:s") + 1], "webvtt")
        self.assertEqual(command[-1], "/output/subtitle.vtt")

        sought = build_subtitle_command(
            Path("/source.mkv"), Path("/output/subtitle.vtt"), 2, start_at=3
        )
        self.assertGreater(sought.index("-ss"), sought.index("-i"))
        self.assertLess(sought.index("-ss"), sought.index("-map"))

    def test_start_at_places_input_seek_before_input(self):
        command = build_ffmpeg_command(
            Path("/source.mkv"), Path("/output"), self.info, mode="progressive",
            segment_duration=2, encoder="vaapi",
            vaapi_device="/dev/dri/renderD128", quality=20, start_at=5,
        )
        self.assertEqual(command[command.index("-ss") + 1], "5")
        self.assertLess(command.index("-ss"), command.index("-i"))


if __name__ == "__main__":
    unittest.main()
