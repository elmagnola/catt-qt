"""Small CORS-enabled HTTP server for HLS playlists and segments."""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import logging
from pathlib import Path
import threading
from urllib.parse import unquote, urlsplit


HLS_MIME_TYPE = "application/vnd.apple.mpegurl"
DEFAULT_BUFFER_SEGMENTS = 4


def read_playlist(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (FileNotFoundError, UnicodeDecodeError):
        return None


def segment_uris(playlist: str) -> list[str]:
    return [
        line.strip() for line in playlist.splitlines()
        if line.strip() and not line.startswith("#")
    ]


def completed_segment_count(path: Path) -> int:
    playlist = read_playlist(path)
    return len(segment_uris(playlist)) if playlist else 0


class PacedPlaylist:
    """Reveal a growing EVENT playlist in request order, starting at segment zero.

    Hardware transcodes can finish much faster than real time. Without pacing, a
    live HLS player joins near the newest segment and skips the beginning. Once
    playback starts, keep a bounded number of completed segments ahead of the
    highest request so a short producer or network hiccup does not empty the
    receiver's buffer. The initial playlist remains one segment to preserve the
    zero-based start on players that otherwise join at the live edge. The larger
    window is enabled only after the receiver reports playback, so a slow first
    segment cannot make a reload look like a new live-edge join.
    """

    def __init__(self, buffer_segments: int = DEFAULT_BUFFER_SEGMENTS):
        if buffer_segments < 1:
            raise ValueError("buffer_segments must be at least 1")
        self._lock = threading.Lock()
        self._buffer_segments = buffer_segments
        self._visible_count = 1
        self._highest_requested = -1
        self._lookahead_active = False

    def activate_lookahead(self) -> None:
        with self._lock:
            self._lookahead_active = True

    def _requested_view(self) -> int:
        if self._highest_requested < 0:
            return 1
        ahead = self._buffer_segments if self._lookahead_active else 1
        return self._highest_requested + ahead + 1

    def render(self, playlist: str) -> str | None:
        lines = playlist.splitlines()
        segment_lines = [
            index for index, line in enumerate(lines)
            if line.strip() and not line.startswith("#")
        ]
        if not segment_lines:
            return None
        complete = any(line.strip() == "#EXT-X-ENDLIST" for line in lines)
        lines = [line for line in lines if line.strip() != "#EXT-X-ENDLIST"]
        segment_lines = [
            index for index, line in enumerate(lines)
            if line.strip() and not line.startswith("#")
        ]
        with self._lock:
            available = len(segment_lines)
            requested_view = max(self._visible_count, self._requested_view())
            self._visible_count = min(max(1, requested_view), available)
            visible_count = self._visible_count
            finished = complete and visible_count == available
        end = segment_lines[visible_count - 1] + 1
        visible_lines = lines[:end]
        if finished:
            visible_lines.append("#EXT-X-ENDLIST")
        return "\n".join(visible_lines) + "\n"

    def note_segment_request(self, playlist: str, requested_uri: str) -> None:
        uris = segment_uris(playlist)
        try:
            index = uris.index(requested_uri)
        except ValueError:
            return
        with self._lock:
            self._highest_requested = max(self._highest_requested, index)
            self._visible_count = max(
                self._visible_count,
                min(self._requested_view(), len(uris)),
            )


class RelayHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 32

    def __init__(
        self, address, directory: Path, *, paced: bool,
        buffer_segments: int = DEFAULT_BUFFER_SEGMENTS,
    ):
        self.directory = Path(directory)
        self.playlist_path = self.directory / "stream.m3u8"
        self.paced_playlist = (
            PacedPlaylist(buffer_segments) if paced else None
        )
        super().__init__(address, RelayRequestHandler)


class RelayRequestHandler(SimpleHTTPRequestHandler):
    # HLS receivers fetch playlists and segments in quick succession. Keep
    # connections alive to avoid repeated TCP handshakes and slow-start on Wi-Fi.
    protocol_version = "HTTP/1.1"
    # Do not let idle keep-alive connections retain handler threads forever.
    # The timeout applies to individual socket operations, not whole segments.
    timeout = 30

    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".m3u8": HLS_MIME_TYPE,
        ".ts": "video/mp2t",
        ".vtt": "text/vtt; charset=utf-8",
    }

    def __init__(self, *args, **kwargs):
        # BaseRequestHandler assigns self.server only inside super().__init__.
        kwargs["directory"] = args[2].directory
        super().__init__(*args, **kwargs)

    def log_message(self, format, *args):
        logging.info("HTTP " + format, *args)

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Range")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        self._serve(send_body=True)

    def do_HEAD(self):
        self._serve(send_body=False)

    def _serve(self, *, send_body: bool):
        path = unquote(urlsplit(self.path).path)
        if path == "/stream.m3u8":
            self._serve_playlist(send_body=send_body)
            return
        if self.server.paced_playlist and path.endswith(".ts"):
            playlist = read_playlist(self.server.playlist_path)
            if playlist:
                self.server.paced_playlist.note_segment_request(
                    playlist, path.rsplit("/", 1)[-1]
                )
        if send_body:
            super().do_GET()
        else:
            super().do_HEAD()

    def _serve_playlist(self, *, send_body: bool):
        playlist = read_playlist(self.server.playlist_path)
        if playlist and self.server.paced_playlist:
            playlist = self.server.paced_playlist.render(playlist)
        if playlist is None:
            self.send_response(503)
            self.send_header("Retry-After", "1")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = playlist.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", HLS_MIME_TYPE)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if send_body:
            self.wfile.write(body)
