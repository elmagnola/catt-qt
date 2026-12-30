import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.OverlaySheet {
    id: sheet
    title: "Device info"

    readonly property var device: cast.current

    function detailRows(details) {
        var rows = [];
        for (var key in details) {
            rows.push({ label: key, value: details[key] });
        }
        return rows;
    }

    ColumnLayout {
        spacing: Kirigami.Units.smallSpacing
        Layout.preferredWidth: Kirigami.Units.gridUnit * 24

        QQC.Label {
            visible: sheet.device === null
            text: "No device selected."
            opacity: 0.7
        }

        Repeater {
            model: sheet.device ? sheet.detailRows(sheet.device.details) : []
            delegate: RowLayout {
                Layout.fillWidth: true
                spacing: Kirigami.Units.largeSpacing

                QQC.Label {
                    text: modelData.label
                    opacity: 0.65
                    Layout.minimumWidth: Kirigami.Units.gridUnit * 5
                }

                QQC.Label {
                    text: modelData.value
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    wrapMode: Text.WrapAnywhere
                    maximumLineCount: 2
                }
            }
        }

        QQC.Button {
            Layout.fillWidth: true
            visible: sheet.device !== null
            icon.name: "view-refresh"
            text: "Refresh"
            onClicked: sheet.device.refreshDetails()
        }
    }

    onOpened: {
        if (device !== null) {
            device.refreshDetails();
        }
    }
}
