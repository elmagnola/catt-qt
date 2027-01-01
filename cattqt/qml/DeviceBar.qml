import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

RowLayout {
    id: bar
    spacing: Kirigami.Units.smallSpacing

    QQC.ComboBox {
        id: deviceCombo
        objectName: "deviceCombo"
        Layout.fillWidth: true
        model: cast.devices
        textRole: "name"
        enabled: cast.count > 0
        implicitHeight: 40
        displayText: cast.count > 0 ? currentText : "No devices found"

        delegate: QQC.ItemDelegate {
            width: deviceCombo.width
            contentItem: QQC.Label {
                text: modelData.name
                color: Ember.text
                elide: Text.ElideRight
                verticalAlignment: Text.AlignVCenter
            }
            highlighted: deviceCombo.highlightedIndex === index
        }

        contentItem: TextInput {
            leftPadding: Kirigami.Units.largeSpacing
            rightPadding: deviceCombo.indicator.width + Kirigami.Units.smallSpacing
            text: deviceCombo.displayText
            color: deviceCombo.enabled ? Ember.text : Ember.textDisabled
            readOnly: true
            clip: true
            verticalAlignment: TextInput.AlignVCenter
        }

        background: Rectangle {
            radius: 8
            color: deviceCombo.pressed ? Ember.controlPressed : Ember.control
            border.width: deviceCombo.activeFocus ? 2 : 1
            border.color: deviceCombo.activeFocus ? Ember.accent : Ember.border
        }

        onActivated: index => cast.selectDevice(index)
    }

    QQC.ToolButton {
        icon.name: "view-refresh"
        enabled: !cast.busy
        implicitWidth: 40
        implicitHeight: 40
        icon.color: enabled ? Ember.text : Ember.textDisabled
        onClicked: cast.rescan()
        QQC.ToolTip.visible: hovered
        QQC.ToolTip.text: "Scan the network for Chromecasts"
    }

    QQC.BusyIndicator {
        visible: cast.busy
        running: cast.busy
        implicitWidth: 28
        implicitHeight: 28
    }

    Connections {
        target: cast
        function onCurrentChanged() {
            deviceCombo.currentIndex = cast.currentIndex
        }
        function onDevicesChanged() {
            deviceCombo.currentIndex = cast.currentIndex
        }
    }
}
