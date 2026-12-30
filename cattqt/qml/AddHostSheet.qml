import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.OverlaySheet {
    id: sheet
    title: "Add device by IP"

    ColumnLayout {
        spacing: Kirigami.Units.smallSpacing
        Layout.preferredWidth: Kirigami.Units.gridUnit * 20

        QQC.Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: "Chromecasts that mDNS discovery can't see can be reached directly by address."
            opacity: 0.7
        }

        QQC.TextField {
            id: hostField
            Layout.fillWidth: true
            placeholderText: "192.168.1.50"
            onAccepted: addButton.clicked()
        }

        QQC.Button {
            id: addButton
            Layout.fillWidth: true
            icon.name: "list-add"
            text: "Add and scan"
            enabled: hostField.text.length > 0
            onClicked: {
                cast.addHost(hostField.text);
                hostField.text = "";
                sheet.close();
            }
        }
    }
}
