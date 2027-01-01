"""Discovery and selection of Chromecast devices, plus UI facing actions."""

import pychromecast
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from . import config
from .castdevice import CastDevice
from .tasks import run_async


class CastManager(QObject):
    devicesChanged = Signal()
    currentChanged = Signal()
    busyChanged = Signal()
    messageChanged = Signal()
    castFormChanged = Signal()
    relayLogChanged = Signal()
    browseRequested = Signal()

    def __init__(self, settings, fetcher, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._fetcher = fetcher
        self._devices = []
        self._index = 0
        self._busy = False
        self._message = ""
        self._browser = None
        self._known_hosts = list(settings["known_hosts"])
        self._replacing = True

        self._source_text = ""
        self._cast_mode = 0
        self._cast_no_subs = False
        self._cast_force_default = False
        self._cast_random = False
        self._cast_seek_to = 0
        self._cast_title = ""
        self._cast_transcode = bool(settings["transcode_enabled"])
        self._relay_verbose = bool(settings["relay_verbose"])
        self._relay_buffer_seconds = int(settings["transcode_buffer_seconds"])
        self._live_fps = int(settings["live_fps"])
        self._live_audio_source = settings["live_audio_source"]
        self._live_restore_portal = bool(settings["live_restore_portal"])
        self._relay_log_lines = []
        self._relay_log_dirty = False
        self._relay_log_timer = QTimer(self)
        self._relay_log_timer.setInterval(200)
        self._relay_log_timer.timeout.connect(self._flush_relay_log)

        fetcher.imageReady.connect(self._on_image_ready)

    # --------------------------------------------------------------- properties

    @Property("QVariantList", notify=devicesChanged)
    def devices(self):
        return self._devices

    @Property(int, notify=devicesChanged)
    def count(self):
        return len(self._devices)

    @Property(int, notify=currentChanged)
    def currentIndex(self):
        return self._index

    @Property(QObject, notify=currentChanged)
    def current(self):
        if 0 <= self._index < len(self._devices):
            return self._devices[self._index]
        return None

    @Property(bool, notify=busyChanged)
    def busy(self):
        return self._busy

    @Property(str, notify=messageChanged)
    def message(self):
        if self._message:
            return self._message
        current = self.current
        return current.message if current is not None else ""

    @Property("QVariantMap", constant=True)
    def settings(self):
        return self._settings

    @Property(str, notify=castFormChanged)
    def sourceText(self):
        return self._source_text

    @sourceText.setter
    def sourceText(self, text):
        text = text or ""
        if text != self._source_text:
            self._source_text = text
            self.castFormChanged.emit()

    @Property(int, notify=castFormChanged)
    def castMode(self):
        return self._cast_mode

    @castMode.setter
    def castMode(self, value):
        value = max(0, min(3, int(value)))
        if value != self._cast_mode:
            self._cast_mode = value
            self.castFormChanged.emit()

    @Property(bool, notify=castFormChanged)
    def castNoSubs(self):
        return self._cast_no_subs

    @castNoSubs.setter
    def castNoSubs(self, value):
        if bool(value) != self._cast_no_subs:
            self._cast_no_subs = bool(value)
            self.castFormChanged.emit()

    @Property(bool, notify=castFormChanged)
    def castForceDefault(self):
        return self._cast_force_default

    @castForceDefault.setter
    def castForceDefault(self, value):
        if bool(value) != self._cast_force_default:
            self._cast_force_default = bool(value)
            self.castFormChanged.emit()

    @Property(bool, notify=castFormChanged)
    def castRandom(self):
        return self._cast_random

    @castRandom.setter
    def castRandom(self, value):
        if bool(value) != self._cast_random:
            self._cast_random = bool(value)
            self.castFormChanged.emit()

    @Property(int, notify=castFormChanged)
    def castSeekTo(self):
        return self._cast_seek_to

    @castSeekTo.setter
    def castSeekTo(self, value):
        value = max(0, int(value))
        if value != self._cast_seek_to:
            self._cast_seek_to = value
            self.castFormChanged.emit()

    @Property(str, notify=castFormChanged)
    def castTitle(self):
        return self._cast_title

    @castTitle.setter
    def castTitle(self, value):
        value = value or ""
        if value != self._cast_title:
            self._cast_title = value
            self.castFormChanged.emit()

    @Property(int, notify=castFormChanged)
    def relayBufferSeconds(self):
        return self._relay_buffer_seconds

    @relayBufferSeconds.setter
    def relayBufferSeconds(self, value):
        value = int(value)
        value = 0 if value <= 0 else max(30, min(60, value))
        if value != self._relay_buffer_seconds:
            self._relay_buffer_seconds = value
            self._settings["transcode_buffer_seconds"] = value
            config.save(self._settings)
            self.castFormChanged.emit()

    @Property(bool, notify=castFormChanged)
    def castTranscode(self):
        return self._cast_transcode

    @castTranscode.setter
    def castTranscode(self, value):
        value = bool(value)
        if value != self._cast_transcode:
            self._cast_transcode = value
            self._settings["transcode_enabled"] = value
            config.save(self._settings)
            self.castFormChanged.emit()

    @Property(bool, notify=castFormChanged)
    def relayVerbose(self):
        return self._relay_verbose

    @relayVerbose.setter
    def relayVerbose(self, value):
        value = bool(value)
        if value != self._relay_verbose:
            self._relay_verbose = value
            self._settings["relay_verbose"] = value
            config.save(self._settings)
            self.castFormChanged.emit()

    @Property(int, notify=castFormChanged)
    def liveFps(self):
        return self._live_fps

    @liveFps.setter
    def liveFps(self, value):
        value = max(1, min(120, int(value)))
        if value != self._live_fps:
            self._live_fps = value
            self._settings["live_fps"] = value
            config.save(self._settings)
            self.castFormChanged.emit()

    @Property(str, notify=castFormChanged)
    def liveAudioSource(self):
        return self._live_audio_source

    @liveAudioSource.setter
    def liveAudioSource(self, value):
        value = (value or "").strip()
        if value != self._live_audio_source:
            self._live_audio_source = value
            self._settings["live_audio_source"] = value
            config.save(self._settings)
            self.castFormChanged.emit()

    @Property(bool, notify=castFormChanged)
    def liveRestorePortal(self):
        return self._live_restore_portal

    @liveRestorePortal.setter
    def liveRestorePortal(self, value):
        value = bool(value)
        if value != self._live_restore_portal:
            self._live_restore_portal = value
            self._settings["live_restore_portal"] = value
            config.save(self._settings)
            self.castFormChanged.emit()

    @Property(str, notify=relayLogChanged)
    def relayLog(self):
        return "".join(self._relay_log_lines)

    @Slot()
    def browseMediaFile(self):
        self.browseRequested.emit()

    @Slot()
    def clearRelayLog(self):
        self._relay_log_lines.clear()
        self._relay_log_dirty = False
        self._relay_log_timer.stop()
        self.relayLogChanged.emit()

    # ------------------------------------------------------------------ discovery

    def _set_busy(self, busy):
        if busy != self._busy:
            self._busy = busy
            self.busyChanged.emit()

    def _set_message(self, message):
        if message != self._message:
            self._message = message
            self.messageChanged.emit()

    def _on_relay_log(self, line):
        if not self._relay_verbose:
            return
        self._relay_log_lines.append(line[:4000])
        limit = max(100, int(self._settings["relay_log_lines"]))
        del self._relay_log_lines[:-limit]
        self._relay_log_dirty = True
        if not self._relay_log_timer.isActive():
            self._relay_log_timer.start()

    def _flush_relay_log(self):
        self._relay_log_timer.stop()
        if self._relay_log_dirty:
            self._relay_log_dirty = False
            self.relayLogChanged.emit()

    @Slot()
    def rescan(self):
        if self._busy:
            return
        self._set_busy(True)
        self._set_message("Scanning network for Chromecast devices…")
        self._replacing = True
        self._discover(self._known_hosts)

    @Slot(str)
    def addHost(self, host):
        host = (host or "").strip()
        if not host or self._busy:
            return
        if host not in self._known_hosts:
            self._known_hosts.append(host)
            if host not in self._settings["known_hosts"]:
                self._settings["known_hosts"].append(host)
                config.save(self._settings)
        self._set_busy(True)
        self._set_message(f"Looking for a Chromecast at {host}…")
        self._replacing = False
        self._discover([host])

    def _discover(self, known_hosts):
        discovery_timeout = float(self._settings["discovery_timeout"])
        connect_timeout = float(self._settings["connect_timeout"])

        def discover():
            casts, browser = pychromecast.get_chromecasts(
                timeout=discovery_timeout, known_hosts=known_hosts or None
            )
            connected = []
            for cast in casts:
                try:
                    cast.wait(timeout=connect_timeout)
                except Exception:
                    continue
                connected.append(cast)
            return connected, browser

        run_async(discover, self._on_discovered, self._on_discovery_failed)

    def _on_discovered(self, result):
        casts, browser = result
        if self._browser is not None:
            self._browser.stop_discovery()
        self._browser = browser
        self._apply_devices(casts, replace=len(casts) > 0 and self._replacing)
        self._set_busy(False)
        self._set_message("" if self._devices else "No Chromecast devices found")

    def _on_discovery_failed(self, error):
        self._set_busy(False)
        self._set_message(f"Discovery failed: {error}")

    def _apply_devices(self, casts, replace):
        previous_key = self.current.deviceId if self.current is not None else None
        if replace:
            retained = []
            for device in self._devices:
                if device.has_running_process():
                    retained.append(device)
                else:
                    device.close()
                    device.deleteLater()
            self._devices = retained
        known_keys = {device.deviceId for device in self._devices}
        for cast in casts:
            key = str(cast.cast_info.uuid or cast.cast_info.host)
            if key in known_keys:
                continue
            device = CastDevice(cast, self._settings, self._fetcher, self)
            device.messageChanged.connect(self.messageChanged)
            device.relayLogReceived.connect(self._on_relay_log)
            reconnect_volume = int(self._settings["reconnect_volume"])
            if reconnect_volume >= 0:
                device.setVolume(reconnect_volume)
            self._devices.append(device)
        keys = [device.deviceId for device in self._devices]
        if previous_key in keys:
            self._index = keys.index(previous_key)
        elif self._index >= len(self._devices):
            self._index = max(0, len(self._devices) - 1)
        self.devicesChanged.emit()
        self.currentChanged.emit()
        current = self.current
        if current is not None:
            current.refreshPreview()

    def _on_image_ready(self, key, _image):
        for device in self._devices:
            if device.deviceId == key:
                device.bumpPreview()

    # ------------------------------------------------------------------ selection

    @Slot(int)
    def selectDevice(self, index):
        if not 0 <= index < len(self._devices) or index == self._index:
            return
        self._index = index
        self.currentChanged.emit()
        self._devices[index].refreshPreview()

    # ------------------------------------------------------------------ actions

    def _options(self):
        return {
            "no_subs": self._cast_no_subs,
            "force_default": self._cast_force_default,
            "random": self._cast_random,
            "seek_to": self._cast_seek_to,
            "title": self._cast_title,
            "transcode": self._cast_transcode,
            "verbose": self._relay_verbose,
            "live_fps": self._live_fps,
            "live_audio_source": self._live_audio_source,
            "live_restore_portal": self._live_restore_portal,
        }

    @Slot()
    def playPause(self):
        device = self.current
        if device is None:
            return
        if device.idle:
            self.cast()
            return
        device.playPause()

    @Slot()
    def cast(self):
        device = self.current
        if device is None:
            self._set_message("No device selected")
            return
        if self._cast_mode == 3:
            device.castLive(self._options())
        elif self._cast_mode == 2:
            device.castSite(self._source_text)
        else:
            device.cast(self._source_text, self._options())

    @Slot()
    def stop(self):
        if self.current is not None:
            self.current.stop()

    @Slot(float)
    def seekTo(self, seconds):
        if self.current is not None:
            self.current.seekTo(seconds)

    @Slot(float)
    def seekRelative(self, delta):
        if self.current is not None:
            self.current.seekRelative(delta)

    @Slot(int)
    def setVolume(self, volume):
        if self.current is not None:
            self.current.setVolume(volume)

    @Slot()
    def toggleMute(self):
        if self.current is not None:
            self.current.toggleMute()

    @Slot()
    def queueNext(self):
        if self.current is not None:
            self.current.queueNext()

    @Slot()
    def queuePrev(self):
        if self.current is not None:
            self.current.queuePrev()

    @Slot(int)
    def setAudioTrack(self, track_id):
        if self.current is not None:
            self.current.setAudioTrack(track_id)

    @Slot(int)
    def setSubtitle(self, track_id):
        if self.current is not None:
            self.current.setSubtitle(track_id)

    @Slot()
    def reboot(self):
        if self.current is not None:
            self.current.reboot()

    @Slot()
    def saveState(self):
        if self.current is not None:
            self.current.saveState()

    @Slot()
    def restoreState(self):
        if self.current is not None:
            self.current.restoreState()

    # ------------------------------------------------------------------ shutdown

    def shutdown(self):
        self._relay_log_timer.stop()
        if self._browser is not None:
            self._browser.stop_discovery()
            self._browser = None
        for device in self._devices:
            device.close()
