"""Cast session lifecycle and command-line interface."""

import argparse
import logging
import math
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid

import pychromecast

from .http import (
    DEFAULT_BUFFER_SEGMENTS,
    HLS_MIME_TYPE,
    RelayHTTPServer,
    completed_segment_count,
)
from .media import (
    TEXT_SUBTITLE_CODECS,
    build_ffmpeg_command,
    build_subtitle_command,
    probe_media,
)


LOGGER = logging.getLogger("catt-qt-relay")
ACTIVE_STATES = {"PLAYING", "PAUSED", "BUFFERING"}
OWNED_GSR_OPTIONS = {"-c", "-k", "-ac", "-o", "-ro", "-ffmpeg-opts"}


def local_address_for(device: str) -> str:
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect((device, 8009))
        return probe.getsockname()[0]
    finally:
        probe.close()


def connect_cast(device: str, timeout: float):
    info = pychromecast.discovery.get_device_info(device, timeout=timeout)
    if info:
        host = (device, 8009, info.uuid, info.model_name, info.friendly_name)
    else:
        # Metadata requests and multicast discovery are optional here. A
        # reachable Chromecast's Cast socket can work without either one.
        host = (device, 8009, None, None, None)
    cast = pychromecast.get_chromecast_from_host(host, timeout=timeout)
    try:
        cast.wait(timeout=timeout)
    except BaseException:
        try:
            cast.disconnect()
        except Exception:
            pass
        raise
    return cast


def terminate_process(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass


class CastSession:
    def __init__(self, args):
        self.args = args
        self.stop_event = threading.Event()
        self.child: subprocess.Popen | None = None
        self.cast = None
        self.server: RelayHTTPServer | None = None
        self.server_thread: threading.Thread | None = None
        self.temp_directory: tempfile.TemporaryDirectory | None = None
        self.url: str | None = None
        self.subtitle_url: str | None = None
        self.playback_started = False
        self.playback_ended = False
        self.signal_number = signal.SIGINT

    def request_stop(self, signal_number, *_):
        self.signal_number = signal_number
        self.stop_event.set()
        # Do not wait for a slow device connection before stopping capture.
        terminate_process(self.child)

    def make_temp_directory(self) -> Path:
        self.temp_directory = tempfile.TemporaryDirectory(prefix="catt-qt-relay-")
        return Path(self.temp_directory.name)

    def start_server(
        self, directory: Path, *, paced: bool,
        buffer_segments: int = DEFAULT_BUFFER_SEGMENTS,
    ) -> None:
        if self.stop_event.is_set():
            raise InterruptedError
        self.server = RelayHTTPServer(
            (self.args.bind, self.args.port), directory, paced=paced,
            buffer_segments=buffer_segments,
        )
        self.server_thread = threading.Thread(
            target=self.server.serve_forever,
            name="catt-qt-relay-http",
            daemon=True,
        )
        self.server_thread.start()
        advertise_ip = self.args.advertise_ip or local_address_for(self.args.device)
        port = self.server.server_address[1]
        # A unique content ID lets the GUI discard late status from a relay
        # that was terminated for a seek or track change, even if the port is reused.
        session_id = uuid.uuid4().hex
        base_url = f"http://{advertise_ip}:{port}"
        self.url = f"{base_url}/stream.m3u8?session={session_id}"
        self.subtitle_url = f"{base_url}/subtitle.vtt?session={session_id}"
        LOGGER.info("Serving %s", self.url)

    def start_child(self, command: list[str]) -> None:
        if self.stop_event.is_set():
            raise InterruptedError
        LOGGER.info("Running %s", " ".join(command))
        self.child = subprocess.Popen(command, start_new_session=True)
        if self.stop_event.is_set():
            terminate_process(self.child)
            raise InterruptedError

    def connect(self) -> None:
        if self.stop_event.is_set():
            raise InterruptedError
        self.cast = connect_cast(self.args.device, self.args.connect_timeout)
        if self.stop_event.is_set():
            raise InterruptedError
        LOGGER.info(
            "Connected to %s", self.cast.cast_info.friendly_name or self.args.device
        )

    def wait_for_segments(self, count: int, timeout: float = 90) -> None:
        playlist = self.server.playlist_path
        deadline = time.monotonic() + timeout
        while not self.stop_event.is_set():
            if completed_segment_count(playlist) >= count:
                return
            if self.child and self.child.poll() is not None:
                raise RuntimeError(
                    f"Media producer exited with code {self.child.returncode} "
                    "before the playlist was ready"
                )
            if time.monotonic() >= deadline:
                raise RuntimeError("Timed out waiting for the first HLS segments")
            self.stop_event.wait(0.1)
        raise InterruptedError

    def wait_for_child(self, *, require_playlist: bool = True) -> None:
        while not self.stop_event.is_set():
            code = self.child.poll()
            if code is not None:
                if code:
                    raise RuntimeError(f"Media producer exited with code {code}")
                if require_playlist and not completed_segment_count(
                    self.server.playlist_path
                ):
                    raise RuntimeError("Media producer created an empty playlist")
                return
            self.stop_event.wait(0.1)
        raise InterruptedError

    def play(self, *, live: bool, seek_to: float = 0) -> None:
        self.cast.media_controller.play_media(
            self.url,
            HLS_MIME_TYPE,
            title=self.args.title,
            stream_type="LIVE" if live else "BUFFERED",
            current_time=seek_to if seek_to > 0 else None,
            subtitles=self.subtitle_url,
            subtitles_lang=getattr(self.args, "subtitle_language", "und"),
            subtitles_mime="text/vtt",
        )
        deadline = time.monotonic() + 60
        while not self.stop_event.is_set():
            status = self.cast.media_controller.status
            if status.player_state in {"PLAYING", "PAUSED"}:
                self.playback_started = True
                if self.server and self.server.paced_playlist:
                    self.server.paced_playlist.activate_lookahead()
                LOGGER.info("Chromecast playback started")
                return
            if status.player_state == "IDLE" and status.idle_reason == "ERROR":
                raise RuntimeError("Chromecast rejected the HLS stream")
            if self.child and self.child.poll() not in (None, 0):
                raise RuntimeError(
                    f"Media producer exited with code {self.child.returncode}"
                )
            if time.monotonic() >= deadline:
                raise RuntimeError("Timed out waiting for Chromecast playback")
            self.stop_event.wait(0.25)
        raise InterruptedError

    def wait_for_playback_end(self, *, live: bool) -> str:
        while not self.stop_event.is_set():
            status = self.cast.media_controller.status
            state = status.player_state
            if state in ACTIVE_STATES:
                self.playback_started = True
            elif state == "IDLE" and self.playback_started:
                reason = status.idle_reason or "FINISHED"
                self.playback_ended = True
                LOGGER.info("Chromecast playback ended: %s", reason)
                return reason
            if self.child and self.child.poll() is not None:
                if live or self.child.returncode:
                    producer = "gpu-screen-recorder" if live else "ffmpeg"
                    raise RuntimeError(
                        f"{producer} exited with code {self.child.returncode}"
                    )
            self.stop_event.wait(0.5)
        raise InterruptedError

    def close(self) -> None:
        self.stop_event.set()
        # Stop producers and remove their files before network calls can block.
        terminate_process(self.child)
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        if self.server_thread:
            self.server_thread.join(timeout=2)
        if self.temp_directory:
            self.temp_directory.cleanup()
        if self.cast:
            try:
                if self.playback_started and not self.playback_ended:
                    self.cast.media_controller.stop()
            except Exception:
                pass
            try:
                self.cast.disconnect()
            except Exception:
                pass


def add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--device", required=True, help="Chromecast IP address")
    parser.add_argument("--bind", default="0.0.0.0", help="HTTP bind address")
    parser.add_argument("--advertise-ip", help="LAN address sent to the Chromecast")
    parser.add_argument("--port", type=int, default=0, help="HTTP port (default: automatic)")
    parser.add_argument("--connect-timeout", type=float, default=15)
    parser.add_argument("--title")


def positive_float(value: str) -> float:
    parsed = float(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="catt-qt-relay",
        description="Serve H.264/AAC HLS to older Chromecast devices.",
    )
    parser.add_argument("--verbose", action="store_true")
    subparsers = parser.add_subparsers(dest="command", required=True)

    file_parser = subparsers.add_parser("file", help="Transcode or remux a local file")
    add_common_arguments(file_parser)
    file_parser.add_argument("source", type=Path)
    file_parser.add_argument(
        "--mode", choices=("progressive", "vod"), default="progressive",
        help="progressive starts promptly; vod waits for a finite seekable playlist",
    )
    file_parser.add_argument(
        "--encoder", choices=("auto", "vaapi", "libx264", "copy"), default="auto"
    )
    file_parser.add_argument("--vaapi-device", default="/dev/dri/renderD128")
    file_parser.add_argument("--segment-duration", type=positive_float, default=2.0)
    file_parser.add_argument(
        "--buffer-segments", type=positive_int, default=DEFAULT_BUFFER_SEGMENTS,
        help="completed segments to keep ahead of playback (default: 4)",
    )
    file_parser.add_argument(
        "--quality", type=int, default=20,
        help="VAAPI QP or libx264 CRF (lower is better; default: 20)",
    )
    file_parser.add_argument("--seek-to", type=float, default=0, help="VOD mode only")
    file_parser.add_argument(
        "--start-at", type=float, default=0,
        help="progressive input offset used when the GUI restarts for a seek",
    )
    file_parser.add_argument("--audio-track", type=int, default=0)
    file_parser.add_argument("--subtitle-track", type=int, default=-1)
    file_parser.add_argument("--subtitle-language", default="und")

    live_parser = subparsers.add_parser(
        "live", help="Run gpu-screen-recorder with direct H.264/AAC HLS output"
    )
    add_common_arguments(live_parser)
    live_parser.add_argument("--gsr-binary", default="gpu-screen-recorder")
    live_parser.add_argument("--segment-duration", type=positive_float, default=2.0)
    live_parser.add_argument("--window-size", type=int, default=4)
    live_parser.add_argument(
        "gsr_args", nargs=argparse.REMAINDER,
        help="Arguments after -- are passed to gpu-screen-recorder",
    )
    return parser


def select_encoder(requested: str, video_codec: str, vaapi_device: str) -> str:
    if requested != "auto":
        return requested
    if video_codec == "h264":
        return "copy"
    if Path(vaapi_device).exists():
        return "vaapi"
    return "libx264"


def run_file(args, session: CastSession) -> int:
    source = args.source.expanduser().resolve()
    if not source.is_file():
        raise RuntimeError(f"{source} does not exist")
    if not math.isfinite(args.seek_to) or not math.isfinite(args.start_at):
        raise RuntimeError("Seek positions must be finite")
    if args.audio_track < 0 or args.subtitle_track < -1:
        raise RuntimeError("Invalid audio or subtitle track selection")
    if args.seek_to < 0 or args.start_at < 0:
        raise RuntimeError("Seek positions must not be negative")
    if args.seek_to and args.mode != "vod":
        raise RuntimeError("--seek-to requires --mode vod")
    if args.start_at and args.mode != "progressive":
        raise RuntimeError("--start-at requires --mode progressive")
    if args.seek_to and args.start_at:
        raise RuntimeError("--seek-to and --start-at are mutually exclusive")
    info = probe_media(source, audio_index=args.audio_track)
    if args.subtitle_track >= len(info.subtitle_codecs):
        raise RuntimeError(f"Subtitle track {args.subtitle_track} does not exist")
    burn_subtitle_index = -1
    if args.subtitle_track >= 0:
        codec = info.subtitle_codecs[args.subtitle_track]
        if codec not in TEXT_SUBTITLE_CODECS:
            # Bitmap subtitles (PGS, DVD) cannot become WebVTT; burn them
            # into the video frames instead.
            burn_subtitle_index = args.subtitle_track
    encoder = select_encoder(args.encoder, info.video_codec, args.vaapi_device)
    if burn_subtitle_index >= 0 and encoder in ("copy", "vaapi"):
        encoder = "libx264"
    LOGGER.info(
        "Input: %s video, %s audio; output: %s%s",
        info.video_codec, info.audio_codec or "none", encoder,
        " (subtitle burn-in)" if burn_subtitle_index >= 0 else "",
    )
    directory = session.make_temp_directory()
    session.start_server(
        directory, paced=args.mode == "progressive",
        buffer_segments=getattr(
            args, "buffer_segments", DEFAULT_BUFFER_SEGMENTS
        ),
    )
    # subtitle_url defaults to a WebVTT endpoint; clear it when there is no
    # WebVTT to serve (no subtitle selected, or bitmap burn-in where the
    # subtitles are already composited into the video frames).
    if burn_subtitle_index >= 0 or args.subtitle_track < 0:
        session.subtitle_url = None
    if args.subtitle_track >= 0 and burn_subtitle_index < 0:
        session.start_child(build_subtitle_command(
            source, directory / "subtitle.vtt", args.subtitle_track,
            start_at=args.start_at,
        ))
        session.wait_for_child(require_playlist=False)
        session.child = None
    command = build_ffmpeg_command(
        source, directory, info, mode=args.mode,
        segment_duration=args.segment_duration, encoder=encoder,
        vaapi_device=args.vaapi_device, quality=args.quality,
        start_at=args.start_at, audio_index=args.audio_track,
        burn_subtitle_index=burn_subtitle_index,
    )
    session.args.title = args.title or source.stem
    session.start_child(command)
    session.connect()
    if args.mode == "vod":
        session.wait_for_child()
    else:
        session.wait_for_segments(1)
    print(f"Casting {source.name} to {args.device}", file=sys.stderr, flush=True)
    session.play(live=args.mode == "progressive", seek_to=args.seek_to)
    reason = session.wait_for_playback_end(live=False)
    return 1 if reason == "ERROR" else 0


def run_live(args, session: CastSession) -> int:
    extra_args = list(args.gsr_args)
    if extra_args and extra_args[0] == "--":
        extra_args.pop(0)
    owned = OWNED_GSR_OPTIONS.intersection(extra_args)
    if owned:
        raise RuntimeError(
            "The relay owns these gpu-screen-recorder options: " + ", ".join(sorted(owned))
        )
    if args.window_size < 2:
        raise RuntimeError("--window-size must be at least 2")
    session.args.title = args.title or "GPU Screen Recorder"
    directory = session.make_temp_directory()
    playlist = directory / "stream.m3u8"
    session.start_server(directory, paced=False)
    hls_options = (
        f"hls_time={args.segment_duration};hls_list_size={args.window_size};"
        "hls_flags=delete_segments"
    )
    command = [
        args.gsr_binary, *extra_args,
        "-c", "hls", "-k", "h264", "-ac", "aac",
        "-o", str(playlist), "-ffmpeg-opts", hls_options,
    ]
    session.start_child(command)
    session.connect()
    session.wait_for_segments(2)
    print(f"Casting live capture to {args.device}", file=sys.stderr, flush=True)
    session.play(live=True)
    reason = session.wait_for_playback_end(live=True)
    return 1 if reason == "ERROR" else 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
    )
    session = CastSession(args)
    previous_handlers = {}
    for signal_number in (signal.SIGINT, signal.SIGTERM):
        previous_handlers[signal_number] = signal.signal(
            signal_number, session.request_stop
        )
    try:
        if args.command == "file":
            return run_file(args, session)
        return run_live(args, session)
    except InterruptedError:
        return 128 + session.signal_number
    except (
        OSError, RuntimeError, subprocess.SubprocessError,
        pychromecast.PyChromecastError,
    ) as error:
        if session.stop_event.is_set():
            return 128 + session.signal_number
        LOGGER.error("%s", error)
        return 1
    finally:
        session.close()
        for signal_number, handler in previous_handlers.items():
            signal.signal(signal_number, handler)


if __name__ == "__main__":
    raise SystemExit(main())
