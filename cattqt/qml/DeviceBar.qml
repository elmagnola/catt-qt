import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

RowLayout {
    id: bar
    spacing: Kirigami.Units.smallSpacing

    QQC.ComboBox {
        id: deviceCombo
        Layout.fillWidth: true
        model: cast.devices
        textRole: "name"
        enabled: cast.count > 0
        displayText: cast.count > 0 ? currentText : "No devices found"

        onActivated: index => cast.selectDevice(index)
    }

    QQC.ToolButton {
        icon.name: "view-refresh"
        enabled: !cast.busy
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
