import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.OverlaySheet {
    id: sheet
    title: "Relay output"

    ColumnLayout {
        spacing: Kirigami.Units.smallSpacing
        Layout.preferredWidth: Kirigami.Units.gridUnit * 24

        QQC.CheckBox {
            text: "Capture verbose relay output"
            checked: cast.relayVerbose
            onToggled: cast.relayVerbose = checked
        }

        QQC.Label {
            Layout.fillWidth: true
            text: "HEVC detection is silent. Enable capture before casting to inspect relay commands, HTTP requests, and warnings."
            wrapMode: Text.WordWrap
            color: Ember.textDim
            font.pointSize: Kirigami.Theme.defaultFont.pointSize * 0.9
        }

        QQC.ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: Kirigami.Units.gridUnit * 12
            clip: true

            QQC.TextArea {
                objectName: "relayLogView"
                readOnly: true
                selectByMouse: true
                wrapMode: TextEdit.WrapAnywhere
                font.family: "monospace"
                text: cast.relayLog
                placeholderText: "No relay output captured yet."
                onTextChanged: cursorPosition = length
            }
        }

        RowLayout {
            Layout.fillWidth: true

            QQC.Button {
                icon.name: "edit-clear"
                text: "Clear"
                enabled: cast.relayLog.length > 0
                onClicked: cast.clearRelayLog()
            }

            Item {
                Layout.fillWidth: true
            }

            QQC.Button {
                icon.name: "dialog-close"
                text: "Close"
                onClicked: sheet.close()
            }
        }
    }
}
