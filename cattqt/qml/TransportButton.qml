import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

// A quiet ten-second seek, or a larger labeled thirty-second seek.
QQC.ToolButton {
    id: control

    required property int seconds
    property bool compact: false

    readonly property bool prominent: Math.abs(seconds) === 30
    readonly property string direction: seconds < 0 ? "Back" : "Forward"

    objectName: (seconds < 0 ? "seekBack" : "seekForward") + Math.abs(seconds)
    implicitWidth: prominent ? (compact ? 46 : 50) : (compact ? 28 : 32)
    implicitHeight: prominent ? 54 : 40
    Layout.alignment: Qt.AlignVCenter
    padding: 0
    Accessible.name: direction + " " + Math.abs(seconds) + " seconds"

    background: Rectangle {
        radius: height / 2
        color: !control.enabled ? "transparent"
               : control.down ? Ember.controlPressed
               : control.hovered ? Ember.controlHover
               : control.prominent ? Ember.control : "transparent"
        border.width: control.activeFocus ? 2 : (control.prominent && control.enabled ? 1 : 0)
        border.color: control.activeFocus ? Ember.accent : Ember.border
        Behavior on color { ColorAnimation { duration: 100 } }
    }

    contentItem: Item {
        Kirigami.Icon {
            source: control.seconds < 0 ? "media-seek-backward" : "media-seek-forward"
            anchors.centerIn: parent
            anchors.verticalCenterOffset: control.prominent ? -7 : 0
            implicitWidth: control.prominent ? 30 : 18
            implicitHeight: implicitWidth
            color: control.enabled ? Ember.text : Ember.textDisabled
        }

        QQC.Label {
            visible: control.prominent
            text: Math.abs(control.seconds) + " s"
            color: control.enabled ? Ember.text : Ember.textDisabled
            font.bold: true
            font.pointSize: 8.5
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 4
        }
    }

    QQC.ToolTip.visible: hovered
    QQC.ToolTip.text: control.Accessible.name
}
