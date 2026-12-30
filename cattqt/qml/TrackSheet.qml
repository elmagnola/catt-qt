import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.OverlaySheet {
    id: sheet

    property var tracks: []
    property int activeTrack: -1
    property bool showOff: true

    signal trackSelected(int trackId)

    function syncChecks() {
        offButton.checked = sheet.showOff && sheet.activeTrack < 0;
        for (var index = 0; index < trackRepeater.count; ++index) {
            var button = trackRepeater.itemAt(index);
            if (button) {
                button.checked = button.trackId === sheet.activeTrack;
            }
        }
    }

    function selectTrack(trackId) {
        trackSelected(trackId);
        close();
    }

    onActiveTrackChanged: syncChecks()
    onTracksChanged: syncChecks()
    onOpened: syncChecks()

    ColumnLayout {
        spacing: Kirigami.Units.smallSpacing
        Layout.preferredWidth: Kirigami.Units.gridUnit * 20

        QQC.RadioButton {
            id: offButton
            objectName: "trackOffButton"
            Layout.fillWidth: true
            visible: sheet.showOff
            text: "Off"
            Component.onCompleted: sheet.syncChecks()
            onClicked: sheet.selectTrack(-1)
        }

        Repeater {
            id: trackRepeater
            model: sheet.tracks

            delegate: QQC.RadioButton {
                id: trackButton
                objectName: "trackButton"

                property int trackId: modelData.id
                readonly property bool supported: modelData.supported !== false
                readonly property bool burnIn: modelData.burn_in === true

                Layout.fillWidth: true
                enabled: supported
                text: modelData.name + (burnIn ? " — burn-in" : (supported ? "" : " — unavailable"))
                Component.onCompleted: checked = trackId === sheet.activeTrack
                onClicked: sheet.selectTrack(trackId)
            }
        }

        QQC.Label {
            visible: sheet.tracks.length === 0
            text: "No tracks available for this media."
            opacity: 0.7
        }
    }
}
