"""Preview images: device screenshots with media artwork as a fallback."""

import requests
from PySide6.QtGui import QImage
from PySide6.QtCore import QObject, Signal
from PySide6.QtQuick import QQuickImageProvider

from .tasks import run_async

REQUEST_TIMEOUT = (2, 5)


def _decode_image(data):
    image = QImage()
    if not data or not image.loadFromData(data):
        return None
    return image


def fetch_preview(ip, screenshot_urls, artwork_urls, try_screenshot):
    """Worker: try a device screenshot first, then the media's artwork."""
    session = requests.Session()
    screenshot_ok = False
    if try_screenshot:
        for template in screenshot_urls:
            url = template.format(ip=ip)
            try:
                response = session.get(url, timeout=REQUEST_TIMEOUT)
            except requests.RequestException:
                continue
            if response.status_code != 200:
                continue
            image = _decode_image(response.content)
            if image is not None:
                return image, True
    for url in artwork_urls:
        try:
            response = session.get(url, timeout=REQUEST_TIMEOUT)
        except requests.RequestException:
            continue
        if response.status_code != 200:
            continue
        image = _decode_image(response.content)
        if image is not None:
            return image, screenshot_ok
    return None, screenshot_ok


class PreviewProvider(QQuickImageProvider):
    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._images = {}

    def store(self, key, image):
        if image is None:
            self._images.pop(key, None)
        else:
            self._images[key] = image

    def requestImage(self, image_id, size, requested_size):
        image = self._images.get(image_id.split("?")[0])
        if image is None:
            image = QImage()
        return image


class PreviewFetcher(QObject):
    imageReady = Signal(str, object)

    def __init__(self, provider, settings, parent=None):
        super().__init__(parent)
        self._provider = provider
        self._settings = settings
        self._screenshot_supported = {}
        self._last_artwork = {}
        self._pending = set()

    def request(self, key, ip, artwork_urls):
        if key in self._pending:
            return
        artwork_key = tuple(artwork_urls)
        screenshots = self._screenshot_supported.get(ip, True)
        if not screenshots and self._last_artwork.get(key) == artwork_key:
            return
        self._last_artwork[key] = artwork_key
        self._pending.add(key)
        screenshot_urls = self._settings["screenshot_urls"]
        run_async(
            lambda: fetch_preview(ip, screenshot_urls, artwork_urls, screenshots),
            lambda result: self._on_result(key, ip, result),
        )

    def _on_result(self, key, ip, result):
        self._pending.discard(key)
        image, screenshot_ok = result
        self._screenshot_supported[ip] = screenshot_ok
        self._provider.store(key, image)
        self.imageReady.emit(key, image)
