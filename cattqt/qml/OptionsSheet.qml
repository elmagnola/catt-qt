import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.OverlaySheet {
    id: sheet
    objectName: "optionsSheet"
    title: "Cast options"
    signal logRequested()

    ColumnLayout {
        spacing: Kirigami.Units.smallSpacing
        Layout.preferredWidth: Kirigami.Units.gridUnit * 20

        QQC.CheckBox {
            text: "Transcode HEVC files automatically (silent)"
            checked: cast.castTranscode
            onToggled: cast.castTranscode = checked
        }

        QQC.Label {
            text: "Forward buffer (seconds)"
            visible: cast.castMode !== 3
        }

        RowLayout {
            Layout.fillWidth: true
            visible: cast.castMode !== 3

            QQC.ButtonGroup { id: bufferChoices }

            component BufferChoice: QQC.RadioButton {
                required property int seconds
                objectName: "bufferChoice" + seconds
                text: seconds === 0 ? "Off" : seconds + " s"
                checked: cast.relayBufferSeconds === seconds
                QQC.ButtonGroup.group: bufferChoices
                Layout.fillWidth: true
                onClicked: cast.relayBufferSeconds = seconds
                QQC.ToolTip.visible: hovered
                QQC.ToolTip.text: seconds === 0
                                  ? "Use the original four-segment limit."
                                  : "Expose up to " + seconds + " seconds of completed file-relay segments after playback begins."
            }

            BufferChoice { seconds: 0 }
            BufferChoice { seconds: 30 }
            BufferChoice { seconds: 45 }
            BufferChoice { seconds: 60 }
        }

        QQC.Label {
            Layout.fillWidth: true
            visible: cast.castMode !== 3
            text: "For file relays: retains earlier segments and exposes more finished segments after playback starts. Restarts may still take time."
            wrapMode: Text.WordWrap
            color: Ember.textDim
            font.pointSize: Kirigami.Theme.defaultFont.pointSize * 0.85
        }

        QQC.CheckBox {
            text: "Capture verbose relay output"
            checked: cast.relayVerbose
            onToggled: cast.relayVerbose = checked
        }

        ConsoleButton {
            Layout.fillWidth: true
            text: "View relay output"
            onClicked: sheet.logRequested()
        }

        Kirigami.Separator {
            Layout.fillWidth: true
            visible: cast.castMode !== 3
        }

        QQC.CheckBox {
            text: "Don't load subtitles automatically"
            visible: cast.castMode !== 3
            checked: cast.castNoSubs
            onToggled: cast.castNoSubs = checked
        }

        QQC.CheckBox {
            text: "Force default Chromecast app"
            visible: cast.castMode !== 3
            checked: cast.castForceDefault
            onToggled: cast.castForceDefault = checked
        }

        QQC.CheckBox {
            text: "Play a random item from a playlist"
            visible: cast.castMode !== 3
            checked: cast.castRandom
            onToggled: cast.castRandom = checked
        }

        QQC.GroupBox {
            Layout.fillWidth: true
            title: "PipeWire capture"
            visible: cast.castMode === 3

            ColumnLayout {
                width: parent.width
                spacing: Kirigami.Units.smallSpacing

                QQC.Label {
                    text: "Capture frames per second"
                }

                QQC.SpinBox {
                    Layout.fillWidth: true
                    from: 1
                    to: 120
                    editable: true
                    value: cast.liveFps
                    onValueModified: cast.liveFps = value
                }

                QQC.Label {
                    text: "PulseAudio/PipeWire audio source"
                }

                QQC.TextField {
                    Layout.fillWidth: true
                    text: cast.liveAudioSource
                    placeholderText: "default_output"
                    onTextEdited: cast.liveAudioSource = text
                }

                QQC.CheckBox {
                    text: "Remember the portal selection"
                    checked: cast.liveRestorePortal
                    onToggled: cast.liveRestorePortal = checked
                }
            }
        }

        Kirigami.Separator {
            Layout.fillWidth: true
        }

        QQC.Label {
            text: "Start playback at (seconds)"
            visible: cast.castMode !== 3
        }

        QQC.SpinBox {
            Layout.fillWidth: true
            visible: cast.castMode !== 3
            from: 0
            to: 86400
            editable: true
            value: cast.castSeekTo
            onValueModified: cast.castSeekTo = value
        }

        QQC.Label {
            text: "Title override"
        }

        QQC.TextField {
            Layout.fillWidth: true
            placeholderText: "Shown on the Chromecast while playing"
            text: cast.castTitle
            onTextEdited: cast.castTitle = text
        }

        ConsoleButton {
            Layout.fillWidth: true
            prominent: true
            text: cast.castMode === 3 ? "Choose screen && cast" : "Cast now"
            onClicked: {
                cast.cast();
                sheet.close();
            }
        }
    }
}
