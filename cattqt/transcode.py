"""Argument construction for catt-qt's integrated media relay."""

import json
import math
import subprocess
import sys

from .relay.http import DEFAULT_BUFFER_SEGMENTS
from .relay.media import TEXT_SUBTITLE_CODECS


def _probe_tracks(streams, codec_type):
    tracks = []
    for stream in streams:
        if stream.get("codec_type") != codec_type:
            continue
        index = len(tracks)
        tags = stream.get("tags") or {}
        codec = stream.get("codec_name") or "unknown"
        language = tags.get("language") or ""
        title = tags.get("title") or ""
        name = title or language or f"{codec_type.title()} {index + 1}"
        details = [value for value in (language if title else "", codec) if value]
        if details:
            name += " (" + ", ".join(details) + ")"
        is_text_subtitle = codec_type == "subtitle" and codec in TEXT_SUBTITLE_CODECS
        tracks.append({
            "id": index,
            "name": name,
            "language": language,
            "codec": codec,
            "default": bool((stream.get("disposition") or {}).get("default")),
            # All subtitle codecs are now selectable: text tracks are
            # extracted to WebVTT, bitmap tracks (PGS/DVD) are burned into
            # the video frames during transcoding.
            "supported": True,
            "burn_in": codec_type == "subtitle" and not is_text_subtitle,
        })
    return tracks


def probe_source_details(source):
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries",
            "stream=codec_type,codec_name:stream_tags=language,title:"
            "stream_disposition=default:format=duration",
            "-of", "json", source,
        ],
        capture_output=True,
        text=True,
        timeout=20,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "ffprobe failed")
    try:
        data = json.loads(result.stdout)
        streams = data["streams"]
        video = next(
            (stream for stream in streams if stream.get("codec_type") == "video"),
            None,
        )
        value = data.get("format", {}).get("duration")
        duration = float(value) if value and value != "N/A" else 0.0
        if not math.isfinite(duration) or duration < 0:
            duration = 0.0
        return {
            "codec": video.get("codec_name") if video else None,
            "duration": duration,
            "audio_tracks": _probe_tracks(streams, "audio"),
            "subtitle_tracks": _probe_tracks(streams, "subtitle"),
        }
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        raise RuntimeError("ffprobe returned invalid stream information") from error


def probe_video_codec_and_duration(source):
    details = probe_source_details(source)
    return details["codec"], details["duration"]


def probe_video_codec(source):
    return probe_source_details(source)["codec"]


def _relay_command(settings, verbose):
    command = [sys.executable, "-m", "cattqt.relay"]
    if verbose or settings.get("relay_verbose", False):
        command.append("--verbose")
    return command


def _connect_timeout(settings):
    try:
        value = float(settings.get("relay_connect_timeout", 3.0))
    except (TypeError, ValueError) as error:
        raise RuntimeError(f"Invalid relay connection timeout: {error}") from error
    if value <= 0:
        raise RuntimeError("relay_connect_timeout must be greater than zero")
    return str(value)


def _extra_args(settings):
    extra_args = settings["transcode_extra_args"] or []
    if not isinstance(extra_args, (list, tuple)) or not all(
        isinstance(argument, str) for argument in extra_args
    ):
        raise RuntimeError("transcode_extra_args must be a list of strings")
    return list(extra_args)


def _buffer_segments(settings, segment_duration):
    explicit_segments = settings.get("transcode_buffer_segments")
    if explicit_segments is not None:
        try:
            buffer_segments = int(explicit_segments)
        except (TypeError, ValueError) as error:
            raise RuntimeError(f"Invalid transcode buffer size: {error}") from error
    else:
        try:
            seconds = float(settings.get("transcode_buffer_seconds", 0))
        except (TypeError, ValueError) as error:
            raise RuntimeError(f"Invalid transcode buffer size: {error}") from error
        if (
            not math.isfinite(seconds)
            or (seconds != 0 and not 30 <= seconds <= 60)
        ):
            raise RuntimeError("transcode_buffer_seconds must be 0 or between 30 and 60")
        buffer_segments = (
            math.ceil(seconds / segment_duration) if seconds else DEFAULT_BUFFER_SEGMENTS
        )
    if not 1 <= buffer_segments <= 256:
        raise RuntimeError("transcode_buffer_segments must be between 1 and 256")
    return buffer_segments


def relay_arguments(
    source, device, settings, *, title="", seek_to=0, start_at=0, verbose=False,
    audio_track=0, subtitle_track=-1, subtitle_language="und",
):
    try:
        mode = settings["transcode_mode"]
        encoder = settings["transcode_encoder"]
        segment_duration = float(settings["transcode_segment_duration"])
        buffer_segments = _buffer_segments(settings, segment_duration)
        seek_to = float(seek_to)
        start_at = float(start_at)
        audio_track = int(audio_track)
        subtitle_track = int(subtitle_track)
        extra_args = _extra_args(settings)
    except KeyError as error:
        raise RuntimeError(f"Missing transcode setting: {error.args[0]}") from error
    except (TypeError, ValueError) as error:
        raise RuntimeError(f"Invalid transcode settings: {error}") from error
    if audio_track < 0 or subtitle_track < -1:
        raise RuntimeError("Invalid audio or subtitle track selection")
    if not isinstance(subtitle_language, str) or not subtitle_language.strip():
        raise RuntimeError("Subtitle language must not be empty")
    subtitle_language = subtitle_language.strip()
    if mode not in ("progressive", "vod"):
        raise RuntimeError("transcode_mode must be 'progressive' or 'vod'")
    if encoder not in ("auto", "vaapi", "libx264", "copy"):
        raise RuntimeError("transcode_encoder is invalid")
    if not math.isfinite(segment_duration) or segment_duration <= 0:
        raise RuntimeError("transcode_segment_duration must be greater than zero")
    if not math.isfinite(seek_to) or not math.isfinite(start_at):
        raise RuntimeError("Seek positions must be finite")
    if seek_to < 0 or start_at < 0:
        raise RuntimeError("Seek positions must not be negative")
    if seek_to and start_at:
        raise RuntimeError("seek_to and start_at are mutually exclusive")
    if start_at and mode != "progressive":
        raise RuntimeError("start_at requires progressive mode")
    # A restored position needs a finite duration; honor it without asking
    # the user to change the progressive default first.
    if seek_to > 0 and mode == "progressive":
        mode = "vod"
    arguments = [
        *_relay_command(settings, verbose),
        "file", source,
        "--device", device,
        "--connect-timeout", _connect_timeout(settings),
        "--mode", mode,
        "--encoder", encoder,
        "--segment-duration", str(segment_duration),
        "--buffer-segments", str(buffer_segments),
        *extra_args,
    ]
    if title:
        arguments += ["--title", title]
    if seek_to > 0:
        arguments += ["--seek-to", f"{seek_to:g}"]
    if start_at > 0:
        arguments += ["--start-at", f"{start_at:g}"]
    if audio_track > 0:
        arguments += ["--audio-track", str(audio_track)]
    if subtitle_track >= 0:
        arguments += [
            "--subtitle-track", str(subtitle_track),
            "--subtitle-language", subtitle_language,
        ]
    return arguments


def portal_arguments(
    device, settings, *, title="", fps=30, audio_source="default_output",
    restore_portal=False, verbose=False,
):
    try:
        fps = int(fps)
        segment_duration = float(settings["live_segment_duration"])
        window_size = int(settings["live_window_size"])
    except (KeyError, TypeError, ValueError) as error:
        raise RuntimeError(f"Invalid PipeWire capture settings: {error}") from error
    if not 1 <= fps <= 120:
        raise RuntimeError("PipeWire capture FPS must be between 1 and 120")
    if not audio_source or not isinstance(audio_source, str):
        raise RuntimeError("PipeWire audio source must not be empty")
    if segment_duration <= 0 or window_size < 2:
        raise RuntimeError("Invalid HLS segment duration or window size")
    arguments = [
        *_relay_command(settings, verbose),
        "live",
        "--device", device,
        "--connect-timeout", _connect_timeout(settings),
        "--segment-duration", str(segment_duration),
        "--window-size", str(window_size),
    ]
    if title:
        arguments += ["--title", title]
    arguments += [
        "--",
        "-w", "portal",
        "-restore-portal-session", "yes" if restore_portal else "no",
        "-f", str(fps),
        "-a", audio_source,
        "-tune", "performance",
        "-keyint", str(segment_duration),
    ]
    return arguments
