"""Argument construction for catt-qt's integrated media relay."""

import json
import subprocess
import sys


def probe_video_codec(source):
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=codec_name", "-of", "json", source,
        ],
        capture_output=True,
        text=True,
        timeout=20,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "ffprobe failed")
    try:
        streams = json.loads(result.stdout)["streams"]
        return streams[0]["codec_name"] if streams else None
    except (KeyError, TypeError, json.JSONDecodeError) as error:
        raise RuntimeError("ffprobe returned invalid stream information") from error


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


def relay_arguments(
    source, device, settings, *, title="", seek_to=0, verbose=False
):
    try:
        mode = settings["transcode_mode"]
        encoder = settings["transcode_encoder"]
        segment_duration = float(settings["transcode_segment_duration"])
        extra_args = _extra_args(settings)
    except KeyError as error:
        raise RuntimeError(f"Missing transcode setting: {error.args[0]}") from error
    except (TypeError, ValueError) as error:
        raise RuntimeError(f"Invalid transcode settings: {error}") from error
    if mode not in ("progressive", "vod"):
        raise RuntimeError("transcode_mode must be 'progressive' or 'vod'")
    if encoder not in ("auto", "vaapi", "libx264", "copy"):
        raise RuntimeError("transcode_encoder is invalid")
    if segment_duration <= 0:
        raise RuntimeError("transcode_segment_duration must be greater than zero")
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
        *extra_args,
    ]
    if title:
        arguments += ["--title", title]
    if seek_to > 0:
        arguments += ["--seek-to", str(seek_to)]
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
