import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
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
            implicitHeight: 40
            onActivated: cast.castMode = currentIndex
            Accessible.name: "Chromecast input route"

            delegate: QQC.ItemDelegate {
                width: routeSelector.width
                contentItem: QQC.Label {
                    text: modelData
                    color: Ember.text
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                }
                highlighted: routeSelector.highlightedIndex === index
            }

            contentItem: TextInput {
                leftPadding: Kirigami.Units.largeSpacing
                rightPadding: routeSelector.indicator.width + Kirigami.Units.smallSpacing
                text: routeSelector.displayText
                color: Ember.text
                readOnly: true
                clip: true
                verticalAlignment: TextInput.AlignVCenter
            }

            background: Rectangle {
                radius: 8
                color: routeSelector.pressed ? Ember.controlPressed : Ember.control
                border.width: routeSelector.activeFocus ? 2 : 1
                border.color: routeSelector.activeFocus ? Ember.accent : Ember.border
            }

            QQC.ToolTip.visible: hovered
            QQC.ToolTip.text: "Choose the data source sent to the Chromecast"
        }

        ConsoleButton {
            objectName: "optionsButton"
            text: "Options"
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

        ConsoleButton {
            objectName: "browseButton"
            text: "Browse"
            implicitWidth: 64
            implicitHeight: 40
            visible: bar.mode === 0
            enabled: visible
            onClicked: cast.browseMediaFile()
            QQC.ToolTip.visible: hovered
            QQC.ToolTip.text: "Choose a file to cast"
        }

        ConsoleButton {
            id: castButton
            objectName: "castButton"
            prominent: true
            text: bar.mode === 3
                  ? "Select & cast"
                  : bar.mode === 2 ? "Cast page"
                  : bar.mode === 1 ? "Cast media" : "Cast"
            enabled: cast.count > 0
            onClicked: cast.cast()
            Accessible.name: "Start Chromecast route"
            Layout.preferredWidth: bar.mode === 3 ? 122 : bar.mode === 1 ? 108 : 92
        }
    }
}
