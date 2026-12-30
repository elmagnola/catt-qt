import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.OverlaySheet {
    id: sheet
    title: "Subtitles"

    readonly property var device: cast.current
    readonly property var tracks: device ? device.subtitleTracks : []

    ColumnLayout {
        spacing: Kirigami.Units.smallSpacing
        Layout.preferredWidth: Kirigami.Units.gridUnit * 20

        // RadioButtons, not checkboxes: exactly one track (or Off) is active
        // at a time, and the control-style indicator avoids icon-theme deps.
        // checked is synced imperatively: a RadioButton click assigns checked
        // internally, which would destroy a declarative binding permanently.
        QQC.RadioButton {
            id: offButton
            Layout.fillWidth: true
            text: "Off"
            Component.onCompleted: sync()
            Connections {
                target: sheet.device
                function onActiveSubtitleTrackChanged() { offButton.sync() }
            }
            function sync() {
                checked = sheet.device && sheet.device.activeSubtitleTrack < 0
            }
            onClicked: {
                cast.setSubtitle(-1);
                sheet.close();
            }
        }

        Repeater {
            model: sheet.tracks
            delegate: QQC.RadioButton {
                id: trackButton
                Layout.fillWidth: true
                text: modelData.name
                Component.onCompleted: sync()
                Connections {
                    target: sheet.device
                    function onActiveSubtitleTrackChanged() { trackButton.sync() }
                }
                function sync() {
                    checked = sheet.device && sheet.device.activeSubtitleTrack === modelData.id
                }
                onClicked: {
                    cast.setSubtitle(modelData.id);
                    sheet.close();
                }
            }
        }

        QQC.Label {
            visible: sheet.tracks.length === 0
            text: "No subtitle tracks available for this media."
            opacity: 0.7
        }
    }
}
