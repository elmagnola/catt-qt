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
    readonly property bool compact: width < 390

    // Symmetric around the primary play target. Long seeks have a larger
    // target and label; the 10-second, queue and stop controls stay quiet.
    RowLayout {
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignHCenter
        spacing: bar.compact ? 2 : 4

        component QuietButton: QQC.ToolButton {
            id: quietButton
            required property string actionIcon
            property bool small: true

            implicitWidth: small ? (bar.compact ? 26 : 30) : (bar.compact ? 30 : 32)
            implicitHeight: implicitWidth
            Layout.alignment: Qt.AlignVCenter
            icon.name: actionIcon
            padding: 0

            background: Rectangle {
                radius: height / 2
                color: quietButton.enabled && quietButton.hovered
                       ? Ember.controlHover : "transparent"
            }
            contentItem: Kirigami.Icon {
                source: quietButton.icon.name
                implicitWidth: 16
                implicitHeight: 16
                color: quietButton.enabled ? Ember.text : Ember.textDisabled
            }
        }

        QuietButton {
            visible: bar.ready && bar.device.hasQueue
            enabled: visible
            actionIcon: "media-skip-backward"
            Accessible.name: "Previous item"
            onClicked: cast.queuePrev()
            QQC.ToolTip.visible: hovered
            QQC.ToolTip.text: Accessible.name
        }

        TransportButton {
            seconds: -30
            compact: bar.compact
            enabled: bar.seekable
            onClicked: cast.seekRelative(seconds)
        }

        TransportButton {
            seconds: -bar.step
            compact: bar.compact
            enabled: bar.seekable
            onClicked: cast.seekRelative(seconds)
        }

        QQC.ToolButton {
            id: playButton
            objectName: "playButton"
            implicitWidth: bar.compact ? 54 : 60
            implicitHeight: implicitWidth
            enabled: bar.ready
            Accessible.name: bar.ready && bar.device.playing ? "Pause" : "Play"
            onClicked: cast.playPause()

            background: Rectangle {
                radius: width / 2
                color: !playButton.enabled
                       ? Ember.control
                       : playButton.down
                         ? Ember.accentPressed
                         : playButton.hovered ? Ember.accentHover : Ember.accent
                border.width: playButton.activeFocus ? 3 : 0
                border.color: Ember.text

                Behavior on color { ColorAnimation { duration: 100 } }
            }

            contentItem: Kirigami.Icon {
                source: bar.ready && bar.device.playing
                        ? "media-playback-pause" : "media-playback-start"
                implicitWidth: 28
                implicitHeight: 28
                color: playButton.enabled ? Ember.accentText : Ember.textDisabled
            }

            QQC.ToolTip.visible: hovered
            QQC.ToolTip.text: Accessible.name
        }

        TransportButton {
            seconds: bar.step
            compact: bar.compact
            enabled: bar.seekable
            onClicked: cast.seekRelative(seconds)
        }

        TransportButton {
            seconds: 30
            compact: bar.compact
            enabled: bar.seekable
            onClicked: cast.seekRelative(seconds)
        }

        QuietButton {
            visible: bar.ready && bar.device.hasQueue
            enabled: visible
            actionIcon: "media-skip-forward"
            Accessible.name: "Next item"
            onClicked: cast.queueNext()
            QQC.ToolTip.visible: hovered
            QQC.ToolTip.text: Accessible.name
        }

        QuietButton {
            objectName: "stopButton"
            enabled: bar.ready
            small: false
            actionIcon: "media-playback-stop"
            Accessible.name: "Stop"
            onClicked: cast.stop()
            QQC.ToolTip.visible: hovered
            QQC.ToolTip.text: Accessible.name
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
