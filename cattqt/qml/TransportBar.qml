import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

ColumnLayout {
    id: bar
    spacing: Kirigami.Units.smallSpacing

    readonly property var device: cast.current
    readonly property bool ready: device !== null
    readonly property bool seekable: ready && device.seekable
    readonly property int step: cast.settings.seek_step_seconds

    // Single compact row: queue/seek flanks, circular play in the
    // middle, stop tucked to the right. No tall spacer row.
    RowLayout {
        Layout.fillWidth: true
        spacing: Kirigami.Units.smallSpacing

        QQC.ToolButton {
            visible: bar.ready && bar.device.hasQueue
            enabled: visible
            icon.name: "media-skip-backward"
            implicitWidth: 40
            implicitHeight: 40
            onClicked: cast.queuePrev()
            QQC.ToolTip.visible: hovered
            QQC.ToolTip.text: "Previous item in queue"
        }

        QQC.ToolButton {
            enabled: bar.seekable
            icon.name: "media-seek-backward"
            implicitWidth: 40
            implicitHeight: 40
            onClicked: cast.seekRelative(-bar.step)
            QQC.ToolTip.visible: hovered
            QQC.ToolTip.text: "Back " + bar.step + " seconds"
        }

        Item {
            Layout.fillWidth: true
        }

        QQC.ToolButton {
            id: playButton
            implicitWidth: 56
            implicitHeight: 56
            enabled: bar.ready
            onClicked: cast.playPause()

            background: Rectangle {
                radius: width / 2
                color: !playButton.enabled
                       ? Qt.rgba(1, 1, 1, 0.08)
                       : playButton.pressed
                         ? Qt.darker(Ember.accent, 1.2)
                         : playButton.hovered
                           ? Qt.lighter(Ember.accent, 1.12)
                           : Ember.accent

                // Soft halo so the play button reads as the focal point.
                border.width: playButton.enabled && playButton.hovered ? 2 : 0
                border.color: Qt.rgba(1, 1, 1, 0.25)
            }

            contentItem: Kirigami.Icon {
                source: bar.ready && bar.device.playing
                        ? "media-playback-pause"
                        : "media-playback-start"
                implicitWidth: 28
                implicitHeight: 28
                color: playButton.enabled
                       ? Ember.accentText
                       : Ember.textDisabled
            }

            QQC.ToolTip.visible: hovered
            QQC.ToolTip.text: "Play / Pause"
        }

        Item {
            Layout.fillWidth: true
        }

        QQC.ToolButton {
            enabled: bar.seekable
            icon.name: "media-seek-forward"
            implicitWidth: 40
            implicitHeight: 40
            onClicked: cast.seekRelative(bar.step)
            QQC.ToolTip.visible: hovered
            QQC.ToolTip.text: "Forward " + bar.step + " seconds"
        }

        QQC.ToolButton {
            visible: bar.ready && bar.device.hasQueue
            enabled: visible
            icon.name: "media-skip-forward"
            implicitWidth: 40
            implicitHeight: 40
            onClicked: cast.queueNext()
            QQC.ToolTip.visible: hovered
            QQC.ToolTip.text: "Next item in queue"
        }

        QQC.ToolButton {
            enabled: bar.ready
            icon.name: "media-playback-stop"
            implicitWidth: 40
            implicitHeight: 40
            onClicked: cast.stop()
            QQC.ToolTip.visible: hovered
            QQC.ToolTip.text: "Stop"
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Kirigami.Units.smallSpacing

        QQC.Label {
            objectName: "positionLabel"
            text: bar.ready ? bar.device.positionText : "0:00"
            font.features: ({ "tnum": 1 })
            horizontalAlignment: Text.AlignRight
            color: Ember.textDim
            font.pointSize: Kirigami.Theme.defaultFont.pointSize * 0.9
            Layout.minimumWidth: Kirigami.Units.gridUnit * 3
        }

        AccentSlider {
            id: seekSlider
            objectName: "seekSlider"
            Layout.fillWidth: true
            enabled: bar.seekable
            from: 0
            to: Math.max(1, bar.ready ? bar.device.duration : 1)
            Accessible.name: "Playback position"

            property bool movePending: false

            onMoved: {
                movePending = true;
                if (!pressed) {
                    seekTimer.restart();
                }
            }
            onPressedChanged: {
                if (pressed) {
                    seekTimer.stop();
                } else if (movePending) {
                    seekTimer.restart();
                }
            }

            Timer {
                id: seekTimer
                interval: 160
                onTriggered: {
                    var requestedValue = seekSlider.value;
                    cast.seekTo(requestedValue);
                    seekSlider.movePending = false;
                }
            }

            Binding {
                target: seekSlider
                property: "value"
                value: bar.ready && !bar.device.live ? bar.device.position : 0
                when: !seekSlider.pressed && !seekSlider.movePending
                restoreMode: Binding.RestoreBindingOrValue
            }
        }

        QQC.Label {
            objectName: "durationLabel"
            text: bar.ready
                  ? (bar.device.live ? "LIVE" : bar.device.durationText)
                  : "0:00"
            font.features: ({ "tnum": 1 })
            color: Ember.textDim
            font.pointSize: Kirigami.Theme.defaultFont.pointSize * 0.9
            Layout.minimumWidth: Kirigami.Units.gridUnit * 3
        }
    }
}