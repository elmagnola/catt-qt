import QtQuick
import QtQuick.Controls as QQC
import org.kde.kirigami as Kirigami

// Slim slider with an amber fill and a light handle, shared by the
// seek and volume bars. The default style slider is too chunky for
// the compact console layout.
QQC.Slider {
    id: control

    implicitHeight: 22

    background: Rectangle {
        y: control.availableHeight / 2 - 2
        height: 4
        radius: 2
        color: Ember.groove

        Rectangle {
            height: parent.height
            radius: 2
            width: control.visualPosition * parent.width
            color: control.enabled ? Ember.accent : Qt.rgba(1, 1, 1, 0.22)
            opacity: control.enabled ? 1.0 : 0.6
        }
    }

    handle: Rectangle {
        x: control.leftPadding
           + control.visualPosition * (control.availableWidth - width)
        y: control.topPadding + (control.availableHeight - height) / 2
        implicitWidth: 14
        implicitHeight: 14
        radius: 7
        color: control.enabled ? Ember.handle : Ember.textDisabled
        border.width: control.down ? 2 : 0
        border.color: Ember.accent
        scale: control.down ? 1.25 : (control.hovered ? 1.1 : 1.0)

        Behavior on scale {
            NumberAnimation { duration: 90 }
        }
    }
}