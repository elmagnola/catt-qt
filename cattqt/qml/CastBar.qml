import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import QtQuick.Dialogs
import org.kde.kirigami as Kirigami

// Route selector plus the input and action appropriate for that route.
ColumnLayout {
    id: bar
    spacing: Kirigami.Units.smallSpacing

    signal optionsRequested()
    readonly property int mode: cast.castMode

    RowLayout {
        Layout.fillWidth: true
        spacing: Kirigami.Units.smallSpacing

        QQC.ComboBox {
            id: routeSelector
            objectName: "routeSelector"
            Layout.fillWidth: true
            model: ["Media file", "Media URL", "Web page", "PipeWire screen / window"]
            currentIndex: cast.castMode
            onActivated: cast.castMode = currentIndex
            Accessible.name: "Chromecast input route"
            QQC.ToolTip.visible: hovered
            QQC.ToolTip.text: "Choose the data source sent to the Chromecast"
        }

        QQC.ToolButton {
            objectName: "optionsButton"
            text: "Options"
            display: QQC.AbstractButton.TextOnly
            implicitWidth: 72
            implicitHeight: 40
            onClicked: bar.optionsRequested()
            QQC.ToolTip.visible: hovered
            QQC.ToolTip.text: "Cast options"
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Kirigami.Units.smallSpacing

        QQC.TextField {
            id: sourceField
            objectName: "sourceField"
            Layout.fillWidth: true
            visible: bar.mode !== 3
            enabled: visible
            placeholderText: bar.mode === 0
                             ? "File path or playlist"
                             : bar.mode === 1
                               ? "https://example.com/video"
                               : "https://example.com/page"
            onTextEdited: cast.sourceText = text
            onAccepted: cast.cast()
        }

        QQC.Label {
            Layout.fillWidth: true
            visible: bar.mode === 3
            text: "KDE's dialog will let you choose a monitor, window, or virtual desktop."
            wrapMode: Text.WordWrap
            color: Ember.textDim
            font.pointSize: Kirigami.Theme.defaultFont.pointSize * 0.9
        }

        Binding {
            target: sourceField
            property: "text"
            value: cast.sourceText
            when: !sourceField.activeFocus
            restoreMode: Binding.RestoreBindingOrValue
        }

        QQC.ToolButton {
            text: "Browse"
            display: QQC.AbstractButton.TextOnly
            implicitWidth: 64
            implicitHeight: 40
            visible: bar.mode === 0
            enabled: visible
            onClicked: fileDialog.open()
            QQC.ToolTip.visible: hovered
            QQC.ToolTip.text: "Choose a file to cast"
        }

        QQC.Button {
            id: castButton
            objectName: "castButton"
            text: bar.mode === 3
                  ? "Select & cast"
                  : bar.mode === 2 ? "Cast page"
                  : bar.mode === 1 ? "Cast media" : "Cast"
            enabled: cast.count > 0
            onClicked: cast.cast()
            Accessible.name: "Start Chromecast route"
            Layout.preferredWidth: bar.mode === 3 ? 122 : bar.mode === 1 ? 108 : 92
            Layout.minimumHeight: 40

            // The desktop style paints buttons from the system palette;
            // override so the primary action carries the ember accent.
            background: Rectangle {
                radius: 8
                color: !castButton.enabled
                       ? Qt.lighter(Ember.surface, 1.2)
                       : castButton.down
                         ? Qt.darker(Ember.accent, 1.15)
                         : castButton.hovered
                           ? Qt.lighter(Ember.accent, 1.1)
                           : Ember.accent
            }
            contentItem: QQC.Label {
                text: castButton.text
                color: castButton.enabled ? Ember.accentText : Ember.textDisabled
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
        }
    }

    FileDialog {
        id: fileDialog
        title: "Choose a file to cast"
        onAccepted: cast.sourceText = decodeURIComponent(
            selectedFile.toString().replace(/^file:\/\//, ""))
    }
}
