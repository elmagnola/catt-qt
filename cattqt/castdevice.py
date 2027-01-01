"""State and control for one Chromecast device."""

import math
import os
import signal
import subprocess
import threading
import time

import requests
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot, Qt

from .tasks import run_async
from .transcode import portal_arguments, probe_source_details, relay_arguments

IDLE_PLAYER_STATES = ("IDLE", "UNKNOWN")
# Only natural completion advances the playlist. ERROR/CANCELLED/INTERRUPTED
# mean the cast failed or was stopped — advancing would skip through every
# unplayable file in the folder without surfacing the error.
FINISHED_IDLE_REASONS = ("FINISHED",)
VOLUME_ECHO_SECONDS = 1.0
VOLUME_SETTLE_MS = 300
SYNC_INTERVAL_MS = 5000
SEEK_STATUS_GRACE_SECONDS = 4.0
RELAY_SEEK_GRACE_SECONDS = 15.0


class _MediaListener:
    def __init__(self, device):
        self.device = device

    def new_media_status(self, status):
        self.device.mediaStatusReceived.emit(status)


class _StatusListener:
    def __init__(self, device):
        self.device = device

    def new_cast_status(self, status):
        self.device.castStatusReceived.emit(status)


class _ConnectionListener:
    def __init__(self, device):
        self.device = device

    def new_connection_status(self, status):
        self.device.connectionStatusReceived.emit(status)


def _kill_relay_children(process):
    """Kill producer process groups if graceful relay shutdown times out."""
    try:
        with open(f"/proc/{process.pid}/task/{process.pid}/children") as children_file:
            children = [int(pid) for pid in children_file.read().split()]
    except (OSError, ValueError):
        children = []
    for pid in children:
        try:
            # The relay starts each producer as a process-group leader.
            os.killpg(pid, signal.SIGKILL)
        except OSError:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass


def _drain_stream(stream, on_line=None):
    try:
        for line in stream:
            if on_line is not None:
                on_line(line)
    except (OSError, ValueError):
        pass


class CastDevice(QObject):
    changed = Signal()
    positionChanged = Signal()
    previewChanged = Signal()
    busyChanged = Signal()
    messageChanged = Signal()
    mediaStatusReceived = Signal(object)
    castStatusReceived = Signal(object)
    connectionStatusReceived = Signal(object)
    relayLogReceived = Signal(str)

    def __init__(self, cast, settings, fetcher, parent=None):
        super().__init__(parent)
        self._cast = cast
        self._settings = settings
        self._fetcher = fetcher

        info = cast.cast_info
        self._key = str(info.uuid or info.host)
        self._ip = info.host
        self._name = info.friendly_name or info.host
        self._model = info.model_name or ""
        self._manufacturer = info.manufacturer or ""

        self._connected = True
        self._busy = False
        self._message = ""
        self._playing = False
        self._paused = False
        self._live = False
        self._finite_source = False
        self._position = 0.0
        self._duration = 0.0
        self._local_duration = 0.0
        self._last_tick = 0.0
        self._seek_target = None
        self._seek_target_until = 0.0
        self._relay_source = None
        self._relay_options = {}
        self._relay_title = ""
        self._relay_mode = None
        self._relay_offset = 0.0
        self._restart_on_seek = False
        self._needs_track_relay = False
        self._track_control = False
        self._awaiting_relay_content = False
        self._stale_relay_content_id = None
        self._volume = round(cast.status.volume_level * 100)
        self._muted = bool(cast.status.volume_muted)
        self._app_name = cast.status.display_name or ""
        self._title = ""
        self._artist = ""
        self._album = ""
        self._audio_tracks = []
        self._active_audio_track = -1
        self._subtitle_tracks = []
        self._active_subtitle_track = -1
        self._artwork_urls = []
        self._media_key = None
        self._preview_revision = 0
        self._device_info = {}
        self._volume_echo_until = 0.0
        self._pending_volume = None
        self._volume_timer = QTimer(self)
        self._volume_timer.setSingleShot(True)
        self._volume_timer.setInterval(VOLUME_SETTLE_MS)
        self._volume_timer.timeout.connect(self._sendPendingVolume)
        self._pending_seek = None
        self._starting = False
        self._process = None
        self._process_name = "catt"
        self._process_is_relay = False
        self._cast_request_serial = 0
        self._local_directory = None
        self._local_filename = None
        self._finish_handled_key = None

        self._message_timer = QTimer(self)
        self._message_timer.setSingleShot(True)
        self._message_timer.timeout.connect(lambda: self._set_message(""))

        self._ticker = QTimer(self)
        self._ticker.setInterval(1000)
        self._ticker.timeout.connect(self._tick)
        self._last_tick = time.monotonic()

        self._process_timer = QTimer(self)
        self._process_timer.setInterval(500)
        self._process_timer.timeout.connect(self._poll_process)

        self._preview_timer = QTimer(self)
        self._preview_timer.setInterval(max(1, int(settings["preview_refresh_seconds"])) * 1000)
        self._preview_timer.timeout.connect(self.refreshPreview)

        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(SYNC_INTERVAL_MS)
        self._sync_timer.timeout.connect(self._sync_status)
        self._sync_timer.start()

        self.mediaStatusReceived.connect(
            self._on_media_status, Qt.ConnectionType.QueuedConnection
        )
        self.castStatusReceived.connect(
            self._on_cast_status, Qt.ConnectionType.QueuedConnection
        )
        self.connectionStatusReceived.connect(
            self._on_connection_status, Qt.ConnectionType.QueuedConnection
        )

        self._media_listener = _MediaListener(self)
        self._status_listener = _StatusListener(self)
        self._connection_listener = _ConnectionListener(self)
        cast.media_controller.register_status_listener(self._media_listener)
        cast.register_status_listener(self._status_listener)
        cast.register_connection_listener(self._connection_listener)

        self._run_quietly(cast.media_controller.update_status)

    def close(self):
        for timer in (
            self._volume_timer, self._sync_timer, self._ticker,
            self._preview_timer, self._process_timer, self._message_timer,
        ):
            timer.stop()
        self.detach()
        try:
            self._cast.disconnect()
        except Exception:
            pass

    def detach(self):
        cast = self._cast
        for register, listener in (
            (cast.media_controller._status_listeners, self._media_listener),
            (cast.socket_client.receiver_controller._status_listeners, self._status_listener),
            (cast.socket_client._connection_listeners, self._connection_listener),
        ):
            try:
                register.remove(listener)
            except (AttributeError, ValueError):
                pass
        self.kill_process()

    # ------------------------------------------------------------------ helpers

    def _run_quietly(self, function):
        def on_error(error):
            self._set_message(str(error))

        run_async(function, None, on_error)

    def _set_message(self, text, timeout=4):
        if text != self._message:
            self._message = text
            self.messageChanged.emit()
        if text and timeout:
            self._message_timer.start(timeout * 1000)
        else:
            self._message_timer.stop()

    def _set_busy(self, busy):
        if busy != self._busy:
            self._busy = busy
            self.busyChanged.emit()

    def has_running_process(self):
        return self._process is not None

    def _catt_arguments(self, *arguments):
        return ["catt", "-d", self._ip, *arguments]

    def _start_process(self, arguments, *, relay=False):
        self._process_is_relay = relay
        self._process_name = "relay" if relay else os.path.basename(arguments[0])
        try:
            self._process = subprocess.Popen(
                arguments,
                close_fds=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
        except OSError as error:
            self._clear_failed_relay_seek()
            self._starting = False
            self._set_message(f"Could not run {self._process_name}: {error}")
            return
        threading.Thread(
            target=_drain_stream,
            args=(self._process.stdout, self.relayLogReceived.emit if relay else None),
            daemon=True,
        ).start()
        self._process_timer.start()

    def _clear_failed_relay_seek(self):
        if not self._awaiting_relay_content:
            return
        self._awaiting_relay_content = False
        self._stale_relay_content_id = None
        self._seek_target = None
        self._restart_on_seek = False
        self._relay_offset = 0.0
        self._playing = False
        self._paused = False
        self._starting = False
        self._ticker.stop()
        self.changed.emit()

    def kill_process(self):
        self._cast_request_serial += 1
        self._starting = False
        process = self._process
        self._process = None
        self._process_timer.stop()
        if process is None:
            return
        try:
            process.terminate()
            timeout = 10 if self._process_is_relay else 2
            process.wait(timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            try:
                if self._process_is_relay:
                    _kill_relay_children(process)
                process.kill()
                process.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                pass

    def _stop_chromecast(self):
        """Stop media and quit the receiver app on the Chromecast.

        Killing a direct catt subprocess leaves the receiver app running on
        the Chromecast. YouTube's idle screen, for example, blocks the
        default media receiver from launching for the next cast. Relay casts
        clean up after themselves via CastSession.close(), so only direct
        casts need this explicit reset.
        """
        def send():
            try:
                self._cast.media_controller.stop()
            except Exception:
                pass
            try:
                self._cast.quit_app()
            except Exception:
                pass
        run_async(send, None, lambda error: None)

    def _prepare_for_new_cast(self):
        """Stop the previous cast cleanly before starting a new one."""
        was_direct = not self._process_is_relay and self._process is not None
        self.kill_process()
        if was_direct:
            self._stop_chromecast()

    def _poll_process(self):
        if self._process is None:
            self._process_timer.stop()
            return
        code = self._process.poll()
        if code is None:
            return
        self._process = None
        self._process_timer.stop()
        self._clear_failed_relay_seek()
        if code != 0:
            self._starting = False
            self._set_message(
                f"Cast failed ({self._process_name} exited with code {code})", timeout=8
            )

    # --------------------------------------------------------------- properties

    @Property(str, constant=True)
    def deviceId(self):
        return self._key

    @Property(str, constant=True)
    def name(self):
        return self._name

    @Property(str, constant=True)
    def host(self):
        return self._ip

    @Property(str, constant=True)
    def model(self):
        return self._model

    @Property(str, notify=changed)
    def appName(self):
        return self._app_name

    @Property(bool, notify=changed)
    def playing(self):
        return self._playing

    @Property(bool, notify=changed)
    def paused(self):
        return self._paused

    @Property(bool, notify=changed)
    def live(self):
        return self._live

    @Property(bool, notify=changed)
    def idle(self):
        return not self._playing and not self._paused

    @Property(str, notify=changed)
    def title(self):
        if self.idle:
            return "Idle"
        return self._title or self._app_name or "Idle"

    @Property(str, notify=changed)
    def subtitle(self):
        parts = [part for part in (self._artist, self._album) if part]
        if parts:
            return " - ".join(parts)
        if self.idle:
            return self._app_name
        return ""

    @Property(bool, notify=changed)
    def connected(self):
        return self._connected

    @Property(int, notify=changed)
    def volume(self):
        return self._volume

    @Property(bool, notify=changed)
    def muted(self):
        return self._muted

    @Property(float, notify=positionChanged)
    def position(self):
        return self._position

    @Property(float, notify=positionChanged)
    def duration(self):
        return self._duration

    @Property(float, notify=positionChanged)
    def progress(self):
        if self._duration <= 0:
            return 0.0
        return min(1.0, self._position / self._duration)

    @Property(str, notify=positionChanged)
    def positionText(self):
        return _format_time(self._position)

    @Property(str, notify=positionChanged)
    def durationText(self):
        return _format_time(self._duration)

    @Property(bool, notify=changed)
    def seekable(self):
        if self._duration <= 0 or self._live or self.idle:
            return False
        if self._restart_on_seek:
            # Progressive HLS is reported as LIVE by the receiver. Seeking is
            # implemented by restarting its finite source at a new offset.
            return self._process is not None and self._relay_source is not None
        status = self._cast.media_controller.status
        return bool(status and status.supports_seek)

    @Property(bool, notify=changed)
    def hasQueue(self):
        status = self._cast.media_controller.status
        return bool(
            status and (status.supports_queue_next or status.supports_queue_prev)
        )

    @Property(bool, notify=changed)
    def trackControlAvailable(self):
        return self._track_control

    @Property("QVariantList", notify=changed)
    def audioTracks(self):
        return self._audio_tracks

    @Property(int, notify=changed)
    def activeAudioTrack(self):
        return self._active_audio_track

    @Property("QVariantList", notify=changed)
    def subtitleTracks(self):
        return self._subtitle_tracks

    @Property(int, notify=changed)
    def activeSubtitleTrack(self):
        return self._active_subtitle_track

    @Property(int, notify=changed)
    def supportedSubtitleTrackCount(self):
        return sum(
            bool(track.get("supported", True)) for track in self._subtitle_tracks
        )

    @Property(str, notify=previewChanged)
    def previewSource(self):
        return f"image://preview/{self._key}?r={self._preview_revision}"

    @Property(bool, notify=busyChanged)
    def busy(self):
        return self._busy

    @Property(str, notify=messageChanged)
    def message(self):
        return self._message

    @Property("QVariantMap", notify=changed)
    def details(self):
        status = self._cast.media_controller.status
        details = {
            "name": self._name,
            "model": self._model,
            "manufacturer": self._manufacturer,
            "host": self._ip,
            "port": str(self._cast.cast_info.port or ""),
            "uuid": self._key,
            "app": self._app_name,
            "volume": f"{self._volume}%",
            "muted": "yes" if self._muted else "no",
            "title": self._title,
            "artist": self._artist,
            "album": self._album,
            "state": status.player_state if status else "",
            "streamType": status.stream_type if status else "",
            "contentType": status.content_type if status else "",
            "contentId": status.content_id if status else "",
            "duration": _format_time(self._duration),
            "position": _format_time(self._position),
            "audioTracks": str(len(self._audio_tracks)),
            "subtitles": str(len(self._subtitle_tracks)),
        }
        details.update(self._device_info)
        return {key: str(value) for key, value in details.items() if value not in (None, "")}

    # ------------------------------------------------------------------ state

    def _update_position(self, status):
        reported = _position_of(status, offset=self._relay_offset)
        if reported is None:
            return
        now = time.monotonic()
        if self._seek_target is not None:
            # LOAD/SEEK status messages can echo the pre-seek position. Keep
            # the optimistic value briefly unless the receiver catches up.
            if (
                now < self._seek_target_until
                and abs(reported - self._seek_target) > 1.0
            ):
                return
            self._seek_target = None
        self._position = reported
        if self._duration > 0:
            self._position = min(self._position, self._duration)
        self._last_tick = now

    def _on_media_status(self, status):
        if self._awaiting_relay_content:
            content_id = status.content_id
            if not content_id or content_id == self._stale_relay_content_id:
                return
            self._awaiting_relay_content = False
            self._stale_relay_content_id = None

        state = status.player_state
        self._playing = state == "PLAYING"
        self._paused = state == "PAUSED"
        self._live = status.stream_type == "LIVE" and not self._finite_source
        self._title = status.title or ""
        self._artist = status.artist or ""
        self._album = status.album_name or ""
        self._duration = _duration_of(status, self._local_duration)
        self._update_position(status)
        if not self._track_control:
            chromecast_tracks = _normalise_tracks(status.subtitle_tracks)
            # Direct catt casts frequently report an empty subtitle list even
            # when the file has embedded tracks. Never let that wipe out the
            # ffprobe results; only defer to the receiver when it actually
            # reports tracks or when no local probe data exists (remote URLs).
            if chromecast_tracks or not self._subtitle_tracks:
                self._subtitle_tracks = chromecast_tracks
            active = list(status.current_subtitle_tracks or [])
            self._active_subtitle_track = active[0] if active else -1

        if self._starting and (self._playing or self._paused):
            self._starting = False
            self._set_message("")

        if self._pending_seek is not None and self._playing:
            position = self._pending_seek
            self._pending_seek = None
            self.seekTo(position)

        media_key = (
            status.content_id,
            self._title,
            status.images[0].url if status.images else None,
        )
        if media_key != self._media_key:
            self._media_key = media_key
            self._artwork_urls = _pick_artwork(status.images)
            self.refreshPreview()

        if self._playing and not self._live:
            if not self._ticker.isActive():
                self._last_tick = time.monotonic()
                self._ticker.start()
            if not self._preview_timer.isActive():
                self._preview_timer.start()
        else:
            self._ticker.stop()
            self._preview_timer.stop()

        if (
            not self._starting
            and state in IDLE_PLAYER_STATES
            and status.idle_reason in FINISHED_IDLE_REASONS
        ):
            if self._finish_handled_key != media_key:
                self._finish_handled_key = media_key
                self._on_playback_finished()
        elif (
            not self._starting
            and state in IDLE_PLAYER_STATES
            and status.idle_reason == "ERROR"
            and self._finish_handled_key != media_key
        ):
            self._finish_handled_key = media_key
            self._starting = False
            self._set_message(
                "Chromecast could not play this file — check relay output for details",
                timeout=8,
            )

        self.changed.emit()
        self.positionChanged.emit()

    def _on_cast_status(self, status):
        self._app_name = status.display_name or self._app_name
        if time.monotonic() >= self._volume_echo_until:
            volume = round(status.volume_level * 100)
            if volume != self._volume:
                self._volume = volume
                self.changed.emit()
        if bool(status.volume_muted) != self._muted:
            self._muted = bool(status.volume_muted)
            self.changed.emit()

    def _on_connection_status(self, status):
        connected = status.status == "CONNECTED"
        if connected == self._connected:
            return
        self._connected = connected
        if not connected:
            self._playing = False
            self._paused = False
            self._ticker.stop()
            self._set_message("Disconnected", timeout=8)
        self.changed.emit()

    def _tick(self):
        if not self._playing or self._live:
            return
        now = time.monotonic()
        elapsed = max(0.0, now - self._last_tick)
        self._last_tick = now
        self._position += elapsed
        if self._duration and self._position >= self._duration:
            self._position = self._duration
            self._ticker.stop()
        self.positionChanged.emit()

    def _sync_status(self):
        if not self._connected:
            return
        self._run_quietly(self._cast.media_controller.update_status)

    def _on_playback_finished(self):
        if self._local_directory is None or self._local_filename is None:
            return
        # Let the current process observe natural completion. If another file
        # follows, cast() terminates it before starting the replacement.
        self._play_next_local_file()

    def _play_next_local_file(self):
        directory = self._local_directory
        filename = self._local_filename
        try:
            names = sorted(
                name
                for name in os.listdir(directory)
                if os.path.splitext(name)[1].lower() in self._settings["media_extensions"]
                and os.path.isfile(os.path.join(directory, name))
            )
        except OSError:
            self._local_directory = None
            self._local_filename = None
            return
        if filename not in names or names.index(filename) >= len(names) - 1:
            self._local_directory = None
            self._local_filename = None
            return
        next_file = os.path.join(directory, names[names.index(filename) + 1])
        self.cast(next_file, {})

    # ------------------------------------------------------------------ actions

    @Slot()
    def refreshPreview(self):
        self._fetcher.request(self._key, self._ip, self._artwork_urls)

    @Slot()
    def bumpPreview(self):
        self._preview_revision += 1
        self.previewChanged.emit()

    @Slot()
    def refreshDetails(self):
        url = self._settings["info_url"].format(ip=self._ip)

        def fetch():
            response = requests.get(url, timeout=(2, 5))
            return response.json()

        def apply(data):
            self._device_info = {
                "firmware": data.get("build_version", ""),
                "releaseTrack": data.get("release_track", ""),
                "wifi": data.get("ssid", ""),
                "mac": data.get("mac_address", ""),
            }
            self.changed.emit()

        run_async(fetch, apply, lambda error: None)

    @Slot()
    def playPause(self):
        if self._playing:
            self._run_quietly(self._cast.media_controller.pause)
        elif self._paused:
            self._run_quietly(self._cast.media_controller.play)

    @Slot()
    def play(self):
        self._run_quietly(self._cast.media_controller.play)

    @Slot()
    def pause(self):
        self._run_quietly(self._cast.media_controller.pause)

    @Slot()
    def stop(self):
        relay_owned = self._process_is_relay and self._process is not None
        self._awaiting_relay_content = False
        self._seek_target = None
        self._pending_seek = None
        self._ticker.stop()
        self.kill_process()
        self._local_directory = None
        self._local_filename = None
        self._starting = False
        self._set_message("Stopping…")
        if not relay_owned:
            self._run_quietly(self._cast.media_controller.stop)

    @Slot(float)
    def seekTo(self, seconds):
        if self._live or (self._restart_on_seek and self._duration <= 0):
            return
        seconds = float(seconds)
        if not math.isfinite(seconds):
            return
        seconds = max(0.0, seconds)
        restart = bool(
            self._duration > 0
            and self._restart_on_seek
            and self._process is not None
            and self._relay_source is not None
        )
        if restart:
            # An input seek exactly at EOF produces no first HLS segment.
            seconds = min(seconds, max(0.0, self._duration - 0.1))
        self._position = seconds
        self._last_tick = time.monotonic()
        self.positionChanged.emit()
        if restart:
            self._restart_progressive_relay(seconds)
            return
        self._seek_target = seconds
        self._seek_target_until = time.monotonic() + SEEK_STATUS_GRACE_SECONDS
        self._run_quietly(lambda: self._cast.media_controller.seek(seconds))

    def _restart_progressive_relay(self, seconds):
        self._restart_relay_at(seconds, message="Seeking…")

    def _restart_relay_at(self, seconds, *, message):
        source = self._relay_source
        if source is None:
            return False
        seconds = max(0.0, float(seconds))
        if self._duration > 0:
            seconds = min(seconds, max(0.0, self._duration - 0.1))
        options = dict(self._relay_options)
        settings = dict(self._settings)
        mode = self._relay_mode or settings["transcode_mode"]
        settings["transcode_mode"] = mode
        progressive = mode == "progressive"
        try:
            arguments = relay_arguments(
                source,
                self._ip,
                settings,
                title=self._relay_title,
                seek_to=0 if progressive else seconds,
                start_at=seconds if progressive else 0,
                verbose=options.get("verbose", settings["relay_verbose"]),
                audio_track=max(0, self._active_audio_track),
                subtitle_track=self._active_subtitle_track,
                subtitle_language=self._selected_subtitle_language(),
            )
        except RuntimeError as error:
            self._set_message(str(error), timeout=8)
            return False
        status = self._cast.media_controller.status
        self._stale_relay_content_id = status.content_id if status else None
        self._awaiting_relay_content = True
        self.kill_process()
        self._relay_mode = mode
        self._restart_on_seek = progressive
        self._relay_offset = seconds if progressive else 0.0
        self._position = seconds
        self._last_tick = time.monotonic()
        self._seek_target = seconds
        self._seek_target_until = time.monotonic() + RELAY_SEEK_GRACE_SECONDS
        self._pending_seek = None
        self._starting = True
        self._set_message(message, timeout=0)
        self._start_process(arguments, relay=True)
        self.changed.emit()
        self.positionChanged.emit()
        return self._process is not None

    @Slot(float)
    def seekRelative(self, delta):
        self.seekTo(self._position + float(delta))

    @Slot()
    def queueNext(self):
        self._run_quietly(self._cast.media_controller.queue_next)

    @Slot()
    def queuePrev(self):
        self._run_quietly(self._cast.media_controller.queue_prev)

    @Slot(int)
    def setVolume(self, volume):
        volume = max(0, min(100, int(volume)))
        self._volume_echo_until = time.monotonic() + VOLUME_ECHO_SECONDS
        if volume != self._volume:
            self._volume = volume
            self.changed.emit()
        # a slider drag fires this per pixel; only the settled value is
        # sent over the network
        self._pending_volume = volume
        self._volume_timer.start(VOLUME_SETTLE_MS)

    def _sendPendingVolume(self):
        if self._pending_volume is None:
            return
        volume = self._pending_volume
        self._pending_volume = None
        self._run_quietly(lambda: self._cast.set_volume(volume / 100))

    @Slot()
    def toggleMute(self):
        muted = not self._muted
        self._muted = muted
        self.changed.emit()
        self._run_quietly(lambda: self._cast.set_volume_muted(muted))

    @Slot(int)
    def setAudioTrack(self, track_id):
        track_id = int(track_id)
        if (
            not self._track_control
            or track_id == self._active_audio_track
            or self._process is None
            or not any(
                track.get("id") == track_id for track in self._audio_tracks
            )
        ):
            return
        previous = self._active_audio_track
        self._active_audio_track = track_id
        if not self._restart_relay_at(self._position, message="Changing audio…"):
            self._active_audio_track = previous
        self.changed.emit()

    @Slot(int)
    def setSubtitle(self, track_id):
        track_id = int(track_id)
        if self._track_control:
            selected = next(
                (
                    track for track in self._subtitle_tracks
                    if track.get("id") == track_id
                ),
                None,
            )
            if (
                track_id == self._active_subtitle_track
                or self._process is None
                or track_id < -1
                or (track_id >= 0 and (
                    selected is None or not selected.get("supported", False)
                ))
            ):
                return
            previous = self._active_subtitle_track
            self._active_subtitle_track = track_id
            if not self._restart_relay_at(
                self._position, message="Changing subtitles…"
            ):
                self._active_subtitle_track = previous
            self.changed.emit()
            return
        self._active_subtitle_track = track_id
        self.changed.emit()
        if track_id < 0:
            self._run_quietly(self._cast.media_controller.disable_subtitle)
        else:
            self._run_quietly(
                lambda: self._cast.media_controller.enable_subtitle(track_id)
            )

    @Slot()
    def reboot(self):
        url = self._settings["reboot_url"].format(ip=self._ip)
        self._set_message("Rebooting…", timeout=0)

        def send():
            requests.post(url, json={"params": "now"}, timeout=(2, 5))

        run_async(send, None, lambda error: self._set_message(f"Reboot failed: {error}", timeout=8))

    @Slot(str, "QVariantMap")
    def cast(self, source, options):
        options = options or {}
        source = (source or "").strip()
        if not source:
            self._set_message("Nothing to cast")
            return
        remote = "://" in source
        if not remote:
            if not os.path.isabs(source):
                self._set_message("Failed to play, please include full path", timeout=8)
                return
            if not os.path.isfile(source):
                self._set_message(f"{source} does not exist", timeout=8)
                return

        title = (options.get("title") or "").strip()
        try:
            seek_to = max(0.0, float(options.get("seek_to", 0) or 0))
        except (TypeError, ValueError):
            self._set_message("Start position must be a number", timeout=8)
            return

        self._prepare_for_new_cast()
        if remote:
            self._local_directory = None
            self._local_filename = None
        else:
            self._local_directory = os.path.dirname(source)
            self._local_filename = os.path.basename(source)

        self._reset_playback_timing(finite_source=not remote, position=seek_to)
        request_serial = self._cast_request_serial
        if not remote:
            self._starting = True
            self._set_message("Casting…", timeout=0)
            run_async(
                lambda: probe_source_details(source),
                lambda details: self._cast_with_probe(
                    request_serial, source, options, title, seek_to, details
                ),
                lambda error: self._cast_probe_failed(
                    request_serial, source, options, title, seek_to, error
                ),
            )
            return
        self._cast_with_codec(
            request_serial, source, remote, options, title, seek_to, None
        )

    def _reset_playback_timing(self, *, finite_source, position=0):
        self._ticker.stop()
        self._finite_source = finite_source
        self._live = False
        self._position = position
        self._duration = 0.0
        self._local_duration = 0.0
        self._last_tick = time.monotonic()
        self._seek_target = None
        self._seek_target_until = 0.0
        self._pending_seek = None
        self._relay_source = None
        self._relay_options = {}
        self._relay_title = ""
        self._relay_mode = None
        self._relay_offset = 0.0
        self._restart_on_seek = False
        self._needs_track_relay = False
        self._track_control = False
        self._audio_tracks = []
        self._active_audio_track = -1
        self._subtitle_tracks = []
        self._active_subtitle_track = -1
        self._awaiting_relay_content = False
        self._stale_relay_content_id = None
        self.changed.emit()
        self.positionChanged.emit()

    def _cast_with_probe(
        self, request_serial, source, options, title, seek_to, details
    ):
        if request_serial != self._cast_request_serial:
            return
        codec = details["codec"]
        duration = details["duration"]
        self._local_duration = duration
        self._duration = duration
        self._audio_tracks = details["audio_tracks"]
        self._subtitle_tracks = details["subtitle_tracks"]
        self._active_audio_track = next(
            (
                track["id"] for track in self._audio_tracks
                if track.get("default")
            ),
            self._audio_tracks[0]["id"] if self._audio_tracks else -1,
        )
        self._active_subtitle_track = -1
        self._needs_track_relay = bool(
            codec
            and (
                len(self._audio_tracks) > 1
                or len(self._subtitle_tracks) > 0
            )
        )
        self.changed.emit()
        self.positionChanged.emit()
        self._cast_with_codec(
            request_serial, source, False, options, title, seek_to, codec
        )

    def _cast_probe_failed(
        self, request_serial, source, options, title, seek_to, error
    ):
        if request_serial != self._cast_request_serial:
            return
        self.relayLogReceived.emit(f"Media probe failed; using direct cast: {error}\n")
        self._cast_with_codec(
            request_serial, source, False, options, title, seek_to, None
        )

    def _selected_subtitle_language(self):
        return next(
            (
                track.get("language") or "und"
                for track in self._subtitle_tracks
                if track.get("id") == self._active_subtitle_track
            ),
            "und",
        )

    def _cast_with_codec(
        self, request_serial, source, remote, options, title, seek_to, codec
    ):
        if request_serial != self._cast_request_serial:
            return
        transcode_enabled = options.get(
            "transcode", self._settings["transcode_enabled"]
        )
        use_relay = bool(
            (
                transcode_enabled
                and codec
                and codec in self._settings["transcode_codecs"]
            )
            or self._needs_track_relay
        )
        verbose = options.get("verbose", self._settings["relay_verbose"])
        if use_relay:
            try:
                arguments = relay_arguments(
                    source, self._ip, self._settings, title=title,
                    seek_to=seek_to, verbose=verbose,
                    audio_track=max(0, self._active_audio_track),
                    subtitle_track=self._active_subtitle_track,
                    subtitle_language=self._selected_subtitle_language(),
                )
            except RuntimeError as error:
                self._starting = False
                self._set_message(str(error), timeout=8)
                return
        else:
            arguments = self._catt_arguments("cast", source)
            if options.get("no_subs"):
                arguments.append("--no-subs")
            if options.get("force_default"):
                arguments.append("--force-default")
            if title:
                arguments += ["--title", title]
            if options.get("random"):
                arguments.append("--random-play")

        if not remote:
            self._relay_source = source
            self._relay_options = dict(options)
            self._relay_title = title
        self._track_control = use_relay and self._needs_track_relay
        if use_relay:
            self._relay_mode = arguments[arguments.index("--mode") + 1]
            self._restart_on_seek = self._relay_mode == "progressive"
        self._pending_seek = seek_to if seek_to > 0 and not use_relay else None
        self._finish_handled_key = None
        self._starting = True
        self._set_message(
            "Preparing seekable transcode…" if use_relay and seek_to > 0 else "Casting…",
            timeout=0,
        )
        self._start_process(arguments, relay=use_relay)
        self.changed.emit()

    @Slot(str)
    def castSite(self, url):
        url = (url or "").strip()
        if not url:
            self._set_message("Nothing to cast")
            return
        if "://" not in url:
            url = "https://" + url
        self._prepare_for_new_cast()
        self._local_directory = None
        self._local_filename = None
        self._reset_playback_timing(finite_source=False)
        self._starting = True
        self._set_message("Casting web page…", timeout=0)
        self._start_process(self._catt_arguments("cast_site", url))

    @Slot("QVariantMap")
    def castLive(self, options):
        options = options or {}
        self._prepare_for_new_cast()
        self._local_directory = None
        self._local_filename = None
        self._reset_playback_timing(finite_source=False)
        try:
            arguments = portal_arguments(
                self._ip,
                self._settings,
                title=(options.get("title") or "").strip(),
                fps=options.get("live_fps", self._settings["live_fps"]),
                audio_source=options.get(
                    "live_audio_source", self._settings["live_audio_source"]
                ),
                restore_portal=options.get(
                    "live_restore_portal", self._settings["live_restore_portal"]
                ),
                verbose=options.get("verbose", self._settings["relay_verbose"]),
            )
        except RuntimeError as error:
            self._set_message(str(error), timeout=8)
            return
        self._pending_seek = None
        self._finish_handled_key = None
        self._starting = True
        self._set_message("Select a screen or window…", timeout=0)
        self._start_process(arguments, relay=True)

    @Slot()
    def saveState(self):
        self._set_message("Saving state…", timeout=0)

        def save():
            result = subprocess.run(
                self._catt_arguments("save"),
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != 0:
                raise RuntimeError((result.stderr or result.stdout).strip())
            return result.stdout

        run_async(
            save,
            lambda _: self._set_message("State saved", timeout=4),
            lambda error: self._set_message(f"Save failed: {error}", timeout=8),
        )

    @Slot()
    def restoreState(self):
        self._set_message("Restoring state…", timeout=0)

        def restore():
            result = subprocess.run(
                self._catt_arguments("restore"),
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != 0:
                raise RuntimeError((result.stderr or result.stdout).strip())
            return result.stdout

        run_async(
            restore,
            lambda _: self._set_message("State restored", timeout=4),
            lambda error: self._set_message(f"Restore failed: {error}", timeout=8),
        )


def _format_time(seconds):
    seconds = max(0, int(round(seconds)))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _duration_of(status, local_duration=0):
    # A finite local source remains authoritative when its growing HLS
    # playlist reports LIVE/zero duration or only the post-seek remainder.
    if local_duration > 0:
        return float(local_duration)
    extra = (status.media_custom_data or {}).get("extraParams")
    if extra:
        bundle = (extra.get("entity") or {}).get("bundle") or {}
        duration = bundle.get("duration")
        if duration:
            return float(duration)
    return float(status.duration or 0)


def _position_of(status, fallback=None, *, offset=0):
    position = status.adjusted_current_time
    if position is None:
        position = status.current_time
    if position is None:
        return fallback
    return float(offset) + float(position)


def _pick_artwork(images, target_width=640):
    urls = [image.url for image in images if image.url]
    if not urls:
        return []
    sized = [image for image in images if image.url and image.width]
    if not sized:
        return urls
    best = min(sized, key=lambda image: abs(image.width - target_width))
    return [best.url] + [url for url in urls if url != best.url]


def _normalise_tracks(tracks):
    result = []
    for track in tracks or []:
        if track.get("type") != "TEXT":
            continue
        track_id = track.get("trackId")
        if track_id is None:
            continue
        result.append(
            {
                "id": int(track_id),
                "name": track.get("name")
                or track.get("language")
                or f"Track {track_id}",
                "language": track.get("language") or "",
                "codec": track.get("codec") or "",
                "default": False,
                "supported": True,
                "burn_in": False,
            }
        )
    return result
