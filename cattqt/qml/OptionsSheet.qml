import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.OverlaySheet {
    id: sheet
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

        QQC.CheckBox {
            text: "Capture verbose relay output"
            checked: cast.relayVerbose
            onToggled: cast.relayVerbose = checked
        }

        QQC.Button {
            Layout.fillWidth: true
            icon.name: "view-list-text"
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

        QQC.Button {
            Layout.fillWidth: true
            icon.name: "media-playlist-append"
            text: cast.castMode === 3 ? "Choose screen && cast" : "Cast now"
            onClicked: {
                cast.cast();
                sheet.close();
            }
        }
    }
}
