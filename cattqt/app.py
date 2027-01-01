"""Application entry point for catt-qt."""

import argparse
import os
import sys

from PySide6.QtCore import QLibraryInfo, QStandardPaths, QTimer, QUrl
from PySide6.QtGui import QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QFileDialog

from . import __version__, config
from .castmanager import CastManager
from .preview import PreviewFetcher, PreviewProvider

HERE = os.path.dirname(os.path.realpath(__file__))
QML_DIR = os.path.join(HERE, "qml")
ICON_FILE = os.path.join(HERE, "chromecast.png")


def parse_arguments(arguments):
    parser = argparse.ArgumentParser(
        prog="catt-qt", description="A control GUI for Chromecasts"
    )
    parser.add_argument(
        "--device",
        action="append",
        default=[],
        metavar="IP",
        help="also look for a Chromecast at this IP address (repeatable)",
    )
    parser.add_argument(
        "--reconnect-volume",
        type=int,
        default=None,
        metavar="0-100",
        help="volume to set when a device connects (default: leave it alone)",
    )
    parser.add_argument(
        "--version", action="version", version=f"catt-qt {__version__}"
    )
    return parser.parse_args(arguments)


def apply_style(settings):
    style = settings.get("qml_style") or "org.kde.desktop"
    import_path = QLibraryInfo.path(QLibraryInfo.LibraryPath.QmlImportsPath)
    if os.path.isdir(os.path.join(import_path, *style.split("."))):
        QQuickStyle.setStyle(style)
    else:
        print(f"catt-qt: Qt Quick style '{style}' is not installed, using the default")


def browse_media_file(manager):
    """Use the desktop's native file picker and retain an exact local path."""
    source = manager.sourceText
    if os.path.isfile(source):
        start_directory = os.path.dirname(os.path.abspath(source))
    elif os.path.isdir(source):
        start_directory = os.path.abspath(source)
    else:
        start_directory = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.HomeLocation
        )
    filename, _ = QFileDialog.getOpenFileName(
        None,
        "Choose a file to cast",
        start_directory,
        "Media files (*.mkv *.mp4 *.m4v *.webm *.ogg *.mp3 *.flac *.wav "
        "*.aac *.m4a *.opus *.avi *.mov *.wmv *.mpg *.mpeg *.jpg *.jpeg "
        "*.png *.m3u *.m3u8 *.pls);;All files (*)",
    )
    if filename:
        manager.sourceText = filename


def run(arguments=None):
    options = parse_arguments(sys.argv[1:] if arguments is None else arguments)
    settings = config.load()
    added_hosts = False
    for host in options.device:
        if host not in settings["known_hosts"]:
            settings["known_hosts"].append(host)
            added_hosts = True
    if added_hosts:
        config.save(settings)
    if options.reconnect_volume is not None:
        # a per-session override, deliberately not persisted
        settings["reconnect_volume"] = max(0, min(100, options.reconnect_volume))

    QApplication.setApplicationName("catt-qt")
    QApplication.setOrganizationName("catt-qt")
    QApplication.setApplicationVersion(__version__)
    QApplication.setDesktopFileName("catt-qt")

    application = QApplication.instance() or QApplication(sys.argv)
    application.setWindowIcon(QIcon(ICON_FILE))
    apply_style(settings)

    provider = PreviewProvider()
    fetcher = PreviewFetcher(provider, settings)
    manager = CastManager(settings, fetcher)
    manager.browseRequested.connect(lambda: browse_media_file(manager))

    engine = QQmlApplicationEngine()
    engine.addImageProvider("preview", provider)
    engine.rootContext().setContextProperty("cast", manager)
    engine.load(QUrl.fromLocalFile(os.path.join(QML_DIR, "Main.qml")))
    if not engine.rootObjects():
        print("catt-qt: failed to load the user interface", file=sys.stderr)
        return 1

    application.aboutToQuit.connect(manager.shutdown)
    QTimer.singleShot(0, manager.rescan)
    return application.exec()


if __name__ == "__main__":
    sys.exit(run())
