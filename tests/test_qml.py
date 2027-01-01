"""Offscreen rendering and interaction tests using the production QML.

Run directly so QPA/offscreen and software rendering are selected before Qt
is initialized, independent of any desktop test runner.
"""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QPoint, QUrl, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

ROOT = Path(__file__).resolve().parent.parent
SCREENSHOT = Path(os.environ.get(
    "CATT_QT_UI_SCREENSHOT", ROOT / "build" / "ui-default.png"
))


_STYLE_CONFIGURED = False


class QmlInteractionTests(unittest.TestCase):
    def create_window(self):
        SCREENSHOT.parent.mkdir(parents=True, exist_ok=True)
        global _STYLE_CONFIGURED
        application = QGuiApplication.instance() or QGuiApplication([sys.argv[0]])
        application.setQuitOnLastWindowClosed(False)
        if not _STYLE_CONFIGURED:
            QQuickStyle.setStyle("org.kde.desktop")
            _STYLE_CONFIGURED = True
        engine = QQmlApplicationEngine()
        fixture = QQmlComponent(engine, QUrl.fromLocalFile(
            str(ROOT / "tests" / "ui_fixture.qml")
        ))
        self.assertEqual(fixture.status(), QQmlComponent.Status.Ready, fixture.errors())
        cast = fixture.create()
        self.assertIsNotNone(cast, fixture.errors())
        engine.rootContext().setContextProperty("cast", cast)
        main = QQmlComponent(engine, QUrl.fromLocalFile(
            str(ROOT / "cattqt" / "qml" / "Main.qml")
        ))
        self.assertEqual(main.status(), QQmlComponent.Status.Ready, main.errors())
        window = main.create()
        self.assertIsNotNone(window, main.errors())
        # The components must outlive their QML objects in the helper scope.
        self._ui_refs = (fixture, cast, main, engine, window)
        return application, engine, cast, window

    def test_file_route_browse_button(self):
        application, engine, cast, window = self.create_window()
        try:
            cast.setProperty("castMode", 0)
            window.show()
            QTest.qWaitForWindowExposed(window)
            button = window.findChild(object, "browseButton")
            self.assertIsNotNone(button)
            self.assertTrue(button.property("visible"))
            QTest.mouseClick(
                window, Qt.MouseButton.LeftButton, pos=button.mapToScene(
                    QPoint(int(button.width() / 2), int(button.height() / 2))
                ).toPoint(),
            )
            self.assertEqual(cast.property("browseCount"), 1)
        finally:
            window.close()
            window.deleteLater()
            cast.deleteLater()
            engine.deleteLater()
            application.processEvents()

    def test_options_read_ahead_choices(self):
        application, engine, cast, window = self.create_window()
        try:
            window.show()
            QTest.qWaitForWindowExposed(window)
            QTest.qWait(350)
            button = window.findChild(object, "optionsButton")
            self.assertIsNotNone(button)
            QTest.mouseClick(
                window, Qt.MouseButton.LeftButton, pos=button.mapToScene(
                    QPoint(int(button.width() / 2), int(button.height() / 2))
                ).toPoint(),
            )
            sheet = window.findChild(object, "optionsSheet")
            self.assertIsNotNone(sheet)
            QTest.qWait(300)
            self.assertTrue(sheet.property("opened"))
            self.assertTrue(sheet.property("visible"))
            for expected in (45, 60, 0, 30):
                option = window.findChild(object, "bufferChoice" + str(expected))
                self.assertIsNotNone(option)
                QTest.mouseClick(
                    window, Qt.MouseButton.LeftButton, pos=option.mapToScene(
                        QPoint(int(option.width() / 2), int(option.height() / 2))
                    ).toPoint(),
                )
                self.assertTrue(option.property("checked"))
                self.assertEqual(cast.property("relayBufferSeconds"), expected)
            self.assertEqual(cast.property("relayBufferSeconds"), 30)
            QTest.qWait(200)
            image = window.grabWindow()
            self.assertFalse(image.isNull(), "Options sheet did not render")
            options_screenshot = SCREENSHOT.with_name("ui-options.png")
            self.assertTrue(image.save(str(options_screenshot)))
        finally:
            window.close()
            window.deleteLater()
            cast.deleteLater()
            engine.deleteLater()
            application.processEvents()

    def test_transport_buttons_slider_and_default_layout(self):
        application, engine, cast, window = self.create_window()
        device = cast.property("current")
        try:
            window.show()
            QTest.qWaitForWindowExposed(window)
            QTest.qWait(350)
            self.assertEqual((window.width(), window.height()), (460, 780))

            for name, expected in (("seekBack30", -30), ("seekForward30", 30)):
                control = window.findChild(object, name)
                self.assertIsNotNone(control, name)
                self.assertTrue(control.property("enabled"), name)
                self.assertGreaterEqual(control.property("implicitWidth"), 45)
                self.assertGreaterEqual(control.property("implicitHeight"), 52)
                self.assertGreaterEqual(
                    control.property("x") + control.property("width"),
                    control.parent().property("x"),
                )
                self.assertLessEqual(
                    control.property("x") + control.property("width"),
                    control.parent().property("x") + control.parent().property("width"),
                )
                QTest.mouseClick(
                    window, Qt.MouseButton.LeftButton, pos=control.mapToScene(
                        QPoint(int(control.width() / 2), int(control.height() / 2))
                    ).toPoint(),
                )
                self.assertEqual(cast.property("lastRelativeSeek"), expected)

            slider = window.findChild(object, "seekSlider")
            self.assertIsNotNone(slider)
            handle_position = slider.mapToScene(QPoint(
                int(slider.width() * 0.7), int(slider.height() / 2)
            )).toPoint()
            QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=handle_position)
            drag_point = handle_position + QPoint(18, 0)
            QTest.mouseMove(window, drag_point, 40)
            requested = slider.property("value")
            ratio = (
                drag_point.x() - slider.mapToScene(QPoint(0, 0)).x()
            ) / slider.width()
            self.assertAlmostEqual(
                requested, device.property("duration") * ratio, delta=15,
            )
            # A receiver position update during a drag must not snap it back.
            device.positionChanged.emit()
            self.assertAlmostEqual(slider.property("value"), requested, delta=0.5)
            QTest.mouseRelease(
                window, Qt.MouseButton.LeftButton,
                pos=handle_position + QPoint(18, 0),
            )
            QTest.qWait(450)
            self.assertAlmostEqual(device.property("lastSeek"), requested, delta=0.5)
            self.assertAlmostEqual(slider.property("value"), requested, delta=0.5)
            self.assertFalse(slider.property("pressed"))

            SCREENSHOT.parent.mkdir(parents=True, exist_ok=True)
            image = window.grabWindow()
            self.assertFalse(image.isNull(), "Offscreen window did not render")
            self.assertTrue(image.save(str(SCREENSHOT)))
        finally:
            window.close()
            window.deleteLater()
            cast.deleteLater()
            engine.deleteLater()
            application.processEvents()


if __name__ == "__main__":
    unittest.main()
