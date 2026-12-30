"""Media probing and FFmpeg command construction."""

from dataclasses import dataclass
from fractions import Fraction
import json
from pathlib import Path
import subprocess


TEXT_SUBTITLE_CODECS = frozenset({"ass", "ssa", "subrip", "mov_text", "webvtt"})


@dataclass(frozen=True)
class MediaInfo:
    video_codec: str
    audio_codec: str | None
    width: int
    height: int
    frames_per_second: float
    duration: float | None
    audio_stream_count: int = 0
    audio_channels: int = 0
    subtitle_codecs: tuple[str, ...] = ()


def probe_media(source: Path, audio_index: int = 0) -> MediaInfo:
    command = [
        "ffprobe", "-v", "error", "-show_entries",
        "stream=codec_type,codec_name,width,height,r_frame_rate,channels:format=duration",
        "-of", "json", str(source),
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=20)
    if result.returncode:
        raise RuntimeError(f"ffprobe failed for {source}: {result.stderr.strip()}")
    try:
        data = json.loads(result.stdout)
        streams = data["streams"]
        video = next(stream for stream in streams if stream.get("codec_type") == "video")
        audio_streams = [
            stream for stream in streams if stream.get("codec_type") == "audio"
        ]
        subtitle_codecs = tuple(
            stream.get("codec_name") or "unknown"
            for stream in streams if stream.get("codec_type") == "subtitle"
        )
        if audio_index < 0 or audio_index >= max(1, len(audio_streams)):
            raise RuntimeError(f"Audio track {audio_index} does not exist in {source}")
        audio = audio_streams[audio_index] if audio_streams else None
        try:
            rate = Fraction(video.get("r_frame_rate") or "30/1")
            # Some containers report 0/0; this value only sizes the output GOP.
            fps = float(rate) if rate > 0 else 30.0
        except (ValueError, ZeroDivisionError):
            fps = 30.0
        duration = data.get("format", {}).get("duration")
        return MediaInfo(
            video_codec=video["codec_name"],
            audio_codec=audio.get("codec_name") if audio else None,
            width=int(video.get("width") or 0),
            height=int(video.get("height") or 0),
            frames_per_second=fps,
            duration=float(duration) if duration and duration != "N/A" else None,
            audio_stream_count=len(audio_streams),
            audio_channels=int(audio.get("channels") or 0) if audio else 0,
            subtitle_codecs=subtitle_codecs,
        )
    except (KeyError, StopIteration, TypeError, ValueError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Could not read media information for {source}: {error}") from error


def build_ffmpeg_command(
    source: Path,
    output_directory: Path,
    info: MediaInfo,
    *,
    mode: str,
    segment_duration: float,
    encoder: str,
    vaapi_device: str,
    quality: int,
    start_at: float = 0,
    audio_index: int = 0,
    burn_subtitle_index: int = -1,
) -> list[str]:
    playlist = output_directory / "stream.m3u8"
    command = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-nostdin", "-y"]
    burning = burn_subtitle_index >= 0
    seeking = start_at > 0
    # Burning bitmap subtitles (PGS/DVD) into the video requires software
    # re-encoding; stream copy and VAAPI overlay cannot composite sparse
    # bitmap subtitle frames reliably.
    if burning and encoder in ("copy", "vaapi"):
        encoder = "libx264"

    # Chromecast's HLS/MPEG-TS player cannot decode multi-channel (5.1+)
    # AAC. Only confirmed stereo/mono AAC is a candidate for stream copy;
    # anything wider or unknown is downmixed to stereo.
    audio_copy_ok = (
        info.audio_codec == "aac" and 0 < info.audio_channels <= 2
    )
    transcode_audio = bool(info.audio_codec) and not audio_copy_ok
    transcode_video = burning or encoder != "copy"

    if seeking and info.audio_codec and transcode_video != transcode_audio:
        # Mixing stream copy and transcode under -ss input seeking resets
        # timestamps inconsistently between the two streams, desyncing A/V
        # by the seek offset. Transcode both so they share one timestamp
        # pipeline. This only triggers for combinations that were already
        # broken; matched copy/copy and transcode/transcode are unaffected.
        transcode_video = True
        transcode_audio = True
        if encoder == "copy":
            encoder = "libx264"

    if encoder == "vaapi" and transcode_video:
        command += [
            "-hwaccel", "vaapi", "-hwaccel_output_format", "vaapi",
            "-vaapi_device", vaapi_device,
        ]
    if seeking:
        # Input seeking is accurate while transcoding and makes the new HLS
        # timeline start at zero; the GUI adds start_at back for display.
        command += ["-ss", str(start_at)]
    command += ["-i", str(source)]

    gop_size = max(1, round(info.frames_per_second * segment_duration))
    if burning:
        # Overlay the bitmap subtitle stream onto the video. eof_action=pass
        # lets video frames through unchanged when no subtitle cue is active.
        # repeatlast=0 prevents a stale subtitle frame from lingering after
        # its display window ends.
        command += [
            "-filter_complex",
            f"[0:v:0][0:s:{burn_subtitle_index}]"
            "overlay=eof_action=pass:repeatlast=0[v]",
            "-map", "[v]",
            "-map", f"0:a:{audio_index}?",
            "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
            "-crf", str(quality), "-pix_fmt", "yuv420p",
            "-bf", "0", "-g", str(gop_size),
        ]
    else:
        command += [
            "-map", "0:v:0", "-map", f"0:a:{audio_index}?",
        ]
        if not transcode_video:
            command += ["-c:v", "copy"]
        elif encoder == "vaapi":
            command += [
                "-vf", "scale_vaapi=format=nv12",
                "-c:v", "h264_vaapi", "-profile:v", "high",
                "-qp", str(quality), "-bf", "0", "-g", str(gop_size),
            ]
        else:
            command += [
                "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
                "-crf", str(quality), "-pix_fmt", "yuv420p",
                "-bf", "0", "-g", str(gop_size),
            ]

    if not info.audio_codec:
        command += ["-an"]
    elif not transcode_audio:
        command += ["-c:a", "copy"]
    else:
        command += ["-c:a", "aac", "-b:a", "192k", "-ac", "2"]

    command += [
        "-f", "hls",
        "-hls_time", str(segment_duration),
        "-hls_list_size", "0",
        "-hls_playlist_type", "event" if mode == "progressive" else "vod",
        # Publish complete files only; readers must never observe a partially
        # written playlist or MPEG-TS segment while FFmpeg is producing it.
        "-hls_flags", "temp_file",
        "-hls_segment_type", "mpegts",
        "-hls_segment_filename", str(output_directory / "segment-%05d.ts"),
        str(playlist),
    ]
    return command


def build_subtitle_command(
    source: Path, output_path: Path, subtitle_index: int, start_at: float = 0
) -> list[str]:
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "warning", "-nostdin", "-y",
        "-i", str(source),
    ]
    if start_at > 0:
        # Output seeking drops earlier cues and shifts the rest onto the new
        # zero-based timeline. Input seeking leaves original subtitle times.
        command += ["-ss", str(start_at)]
    command += [
        "-map", f"0:s:{subtitle_index}",
        "-c:s", "webvtt",
        "-f", "webvtt", str(output_path),
    ]
    return command
