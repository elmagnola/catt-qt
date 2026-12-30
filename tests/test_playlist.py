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


def make_playlist(count: int, *, complete: bool = False) -> str:
    lines = [
        "#EXTM3U",
        "#EXT-X-VERSION:3",
        "#EXT-X-TARGETDURATION:1",
        "#EXT-X-MEDIA-SEQUENCE:0",
        "#EXT-X-PLAYLIST-TYPE:EVENT",
    ]
    for index in range(count):
        lines.extend(("#EXTINF:1.0,", f"segment-{index:05d}.ts"))
    if complete:
        lines.append("#EXT-X-ENDLIST")
    return "\n".join(lines) + "\n"


class PacedPlaylistTests(unittest.TestCase):
    def test_playlist_starts_at_zero_and_advances_on_segment_requests(self):
        paced = PacedPlaylist(buffer_segments=1)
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

    def test_lookahead_is_bounded_and_advances_with_requests(self):
        paced = PacedPlaylist(buffer_segments=3)
        playlist = make_playlist(8)
        self.assertEqual(segment_uris(paced.render(playlist)), ["segment-00000.ts"])

        paced.note_segment_request(playlist, "segment-00000.ts")
        # Before playback is confirmed, retain the original one-segment
        # lookahead so a reload cannot select a later live-edge segment.
        self.assertEqual(
            segment_uris(paced.render(playlist)),
            ["segment-00000.ts", "segment-00001.ts"],
        )
        paced.activate_lookahead()
        expected = [f"segment-{index:05d}.ts" for index in range(4)]
        self.assertEqual(segment_uris(paced.render(playlist)), expected)
        # Producing more segments must not expose the live edge without a
        # corresponding receiver request.
        self.assertEqual(segment_uris(paced.render(make_playlist(12))), expected)

        paced.note_segment_request(playlist, "segment-00001.ts")
        expected.append("segment-00004.ts")
        self.assertEqual(segment_uris(paced.render(make_playlist(12))), expected)

    def test_short_complete_playlist_still_reaches_endlist(self):
        paced = PacedPlaylist(buffer_segments=4)
        playlist = make_playlist(2, complete=True)
        self.assertNotIn("#EXT-X-ENDLIST", paced.render(playlist))
        paced.note_segment_request(playlist, "segment-00000.ts")
        rendered = paced.render(playlist)
        self.assertEqual(len(segment_uris(rendered)), 2)
        self.assertIn("#EXT-X-ENDLIST", rendered)

    def test_buffer_size_must_be_positive(self):
        with self.assertRaises(ValueError):
            PacedPlaylist(buffer_segments=0)


class MediaCommandTests(unittest.TestCase):
    def setUp(self):
        self.info = MediaInfo(
            "hevc", "aac", 1920, 1080, 30, 10, audio_channels=2
        )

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
        self.assertEqual(command[command.index("-hls_flags") + 1], "temp_file")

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

    def test_burn_subtitle_forces_libx264_and_overlay_filter(self):
        """Bitmap subtitle burn-in must re-encode with libx264 and use
        filter_complex overlay instead of stream copy."""
        command = build_ffmpeg_command(
            Path("/source.mkv"), Path("/output"), self.info, mode="progressive",
            segment_duration=2, encoder="copy",
            vaapi_device="/dev/dri/renderD128", quality=20,
            burn_subtitle_index=0,
        )
        # Stream copy is overridden for video — burn-in requires re-encoding.
        # Audio copy is fine and expected.
        video_codec_idx = command.index("-c:v")
        self.assertEqual(command[video_codec_idx + 1], "libx264")
        self.assertIn("libx264", command)
        # Filter graph overlays the subtitle stream onto video
        filter_idx = command.index("-filter_complex")
        filter_graph = command[filter_idx + 1]
        self.assertIn("[0:v:0][0:s:0]", filter_graph)
        self.assertIn("overlay", filter_graph)
        self.assertIn("eof_action=pass", filter_graph)
        # Video output comes from the filter, not direct stream mapping
        self.assertIn("[v]", command)
        self.assertNotIn("0:v:0", command[command.index("-map") + 1])

    def test_burn_subtitle_overrides_vaapi_to_libx264(self):
        """VAAPI cannot reliably overlay sparse bitmap subtitle frames."""
        command = build_ffmpeg_command(
            Path("/source.mkv"), Path("/output"), self.info, mode="progressive",
            segment_duration=2, encoder="vaapi",
            vaapi_device="/dev/dri/renderD128", quality=20,
            burn_subtitle_index=1,
        )
        self.assertIn("libx264", command)
        self.assertNotIn("h264_vaapi", command)
        self.assertNotIn("scale_vaapi", command)
        filter_idx = command.index("-filter_complex")
        self.assertIn("[0:s:1]", command[filter_idx + 1])

    def test_no_burn_subtitle_preserves_copy_mode(self):
        """Without burn-in, H.264 stream copy is retained."""
        h264_info = MediaInfo(
            "h264", "aac", 1920, 1080, 30, 10, audio_channels=2
        )
        command = build_ffmpeg_command(
            Path("/source.mkv"), Path("/output"), h264_info, mode="progressive",
            segment_duration=2, encoder="copy",
            vaapi_device="/dev/dri/renderD128", quality=20,
        )
        self.assertIn("copy", command)
        self.assertNotIn("-filter_complex", command)

    def test_multi_channel_aac_is_downmixed_to_stereo(self):
        """5.1 AAC cannot be stream-copied to HLS — Chromecast fails to
        decode it. Must re-encode to stereo."""
        surround_info = MediaInfo(
            "hevc", "aac", 1920, 1080, 30, 10, audio_channels=6
        )
        command = build_ffmpeg_command(
            Path("/source.mkv"), Path("/output"), surround_info,
            mode="progressive", segment_duration=2, encoder="vaapi",
            vaapi_device="/dev/dri/renderD128", quality=20,
        )
        audio_codec_idx = command.index("-c:a")
        self.assertEqual(command[audio_codec_idx + 1], "aac")
        self.assertEqual(command[command.index("-ac") + 1], "2")

    def test_unknown_channel_count_aac_is_reencoded(self):
        """When ffprobe doesn't report channels, err on the side of
        re-encoding rather than risk copying incompatible audio."""
        unknown_info = MediaInfo(
            "hevc", "aac", 1920, 1080, 30, 10, audio_channels=0
        )
        command = build_ffmpeg_command(
            Path("/source.mkv"), Path("/output"), unknown_info,
            mode="progressive", segment_duration=2, encoder="vaapi",
            vaapi_device="/dev/dri/renderD128", quality=20,
        )
        audio_codec_idx = command.index("-c:a")
        self.assertEqual(command[audio_codec_idx + 1], "aac")
        self.assertEqual(command[command.index("-ac") + 1], "2")

        sought = build_subtitle_command(
            Path("/source.mkv"), Path("/output/subtitle.vtt"), 2, start_at=3
        )
        self.assertGreater(sought.index("-ss"), sought.index("-i"))
        self.assertLess(sought.index("-ss"), sought.index("-map"))

    def _av_codecs(self, command):
        video = command[command.index("-c:v") + 1]
        audio = command[command.index("-c:a") + 1] if "-c:a" in command else None
        return video, audio

    def test_seek_with_transcoded_video_forces_audio_transcode(self):
        """-ss input seeking resets timestamps inconsistently between a
        transcoded stream and a stream-copied one, desyncing A/V by the
        seek offset. When video is transcoded, audio must be too."""
        stereo = MediaInfo(
            "hevc", "aac", 1920, 1080, 30, 10, audio_channels=2
        )
        # No seek: stereo AAC copy alongside VAAPI video is fine.
        cmd = build_ffmpeg_command(
            Path("/s.mkv"), Path("/o"), stereo, mode="progressive",
            segment_duration=2, encoder="vaapi",
            vaapi_device="/dev/dri/renderD128", quality=20,
        )
        self.assertEqual(self._av_codecs(cmd), ("h264_vaapi", "copy"))
        # With seek: audio must be transcoded to match video.
        cmd = build_ffmpeg_command(
            Path("/s.mkv"), Path("/o"), stereo, mode="progressive",
            segment_duration=2, encoder="vaapi",
            vaapi_device="/dev/dri/renderD128", quality=20, start_at=5,
        )
        self.assertEqual(self._av_codecs(cmd), ("h264_vaapi", "aac"))

    def test_seek_with_burnin_forces_audio_transcode(self):
        """Burn-in always transcodes video; seeking must not leave audio
        as a stream copy or A/V desyncs."""
        stereo = MediaInfo(
            "hevc", "aac", 1920, 1080, 30, 10, audio_channels=2
        )
        cmd = build_ffmpeg_command(
            Path("/s.mkv"), Path("/o"), stereo, mode="progressive",
            segment_duration=2, encoder="copy",
            vaapi_device="/dev/dri/renderD128", quality=20,
            start_at=5, burn_subtitle_index=0,
        )
        self.assertEqual(self._av_codecs(cmd), ("libx264", "aac"))

    def test_seek_with_copied_video_and_surround_audio_forces_video_transcode(self):
        """When audio must be transcoded (5.1) but video would be copied,
        seeking forces video transcode too — a copied video stream and a
        transcoded audio stream desync under -ss."""
        surround_h264 = MediaInfo(
            "h264", "aac", 1920, 1080, 30, 10, audio_channels=6
        )
        cmd = build_ffmpeg_command(
            Path("/s.mkv"), Path("/o"), surround_h264, mode="progressive",
            segment_duration=2, encoder="copy",
            vaapi_device="/dev/dri/renderD128", quality=20, start_at=5,
        )
        self.assertEqual(self._av_codecs(cmd), ("libx264", "aac"))

    def test_seek_with_both_copy_stays_copy(self):
        """Matched copy/copy under seek keeps A/V sync (both streams keep
        original timestamps); don't force transcoding unnecessarily."""
        stereo_h264 = MediaInfo(
            "h264", "aac", 1920, 1080, 30, 10, audio_channels=2
        )
        cmd = build_ffmpeg_command(
            Path("/s.mkv"), Path("/o"), stereo_h264, mode="progressive",
            segment_duration=2, encoder="copy",
            vaapi_device="/dev/dri/renderD128", quality=20, start_at=5,
        )
        self.assertEqual(self._av_codecs(cmd), ("copy", "copy"))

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
