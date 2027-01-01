"""User configurable settings for catt-qt.

Edit ~/.config/catt-qt/settings.json to change these without touching code.
"""

import json
import os
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "catt-qt"
CONFIG_FILE = CONFIG_DIR / "settings.json"

DEFAULTS = {
    "known_hosts": [],
    "reconnect_volume": -1,
    "discovery_timeout": 5.0,
    "connect_timeout": 10.0,
    "preview_refresh_seconds": 10,
    "screenshot_urls": [
        "http://{ip}:8008/setup/screenshot",
        "http://{ip}:8008/setup/screenshot?format=jpeg",
    ],
    "info_url": "http://{ip}:8008/setup/eureka_info",
    "reboot_url": "http://{ip}:8008/setup/reboot",
    "seek_step_seconds": 10,
    "transcode_enabled": True,
    "transcode_codecs": ["hevc"],
    "transcode_mode": "progressive",
    "transcode_encoder": "auto",
    "transcode_segment_duration": 1.0,
    # Default seconds of forward buffering for file relays; older hand-edited
    # transcode_buffer_segments overrides remain supported by transcode.py.
    "transcode_buffer_seconds": 30,
    "transcode_extra_args": [],
    "relay_verbose": False,
    "relay_log_lines": 500,
    "relay_connect_timeout": 3.0,
    "live_fps": 30,
    "live_audio_source": "default_output",
    "live_restore_portal": False,
    "live_segment_duration": 1.0,
    "live_window_size": 4,
    "media_extensions": [
        ".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4v", ".ts", ".flv",
        ".mp3", ".flac", ".ogg", ".opus", ".wav", ".m4a", ".aac",
        ".jpg", ".jpeg", ".png", ".gif", ".webp",
    ],
    "window_width": 460,
    "window_height": 780,
    "qml_style": "org.kde.desktop",
}


def write_defaults():
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(DEFAULTS, indent=2) + "\n")
    except OSError:
        pass


def load():
    settings = dict(DEFAULTS)
    try:
        stored = json.loads(CONFIG_FILE.read_text())
        if isinstance(stored, dict):
            settings.update(stored)
    except FileNotFoundError:
        write_defaults()
    except (OSError, ValueError, TypeError):
        pass
    return settings


def save(settings):
    """Persist the whole settings dict, atomically: a crash or kill between
    mutations can then never leave a half-written or lost config file."""
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        temp_file = CONFIG_FILE.with_name(CONFIG_FILE.name + ".tmp")
        temp_file.write_text(json.dumps(settings, indent=2) + "\n")
        os.replace(temp_file, CONFIG_FILE)
    except OSError:
        pass
