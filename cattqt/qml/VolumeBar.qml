import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

RowLayout {
    id: bar
    spacing: Kirigami.Units.smallSpacing

    readonly property var device: cast.current
    readonly property bool ready: device !== null
    readonly property bool muted: ready && device.muted

    QQC.ToolButton {
        enabled: bar.ready
        icon.name: bar.muted ? "audio-volume-muted" : "audio-volume-high"
        icon.color: enabled ? Ember.text : Ember.textDisabled
        implicitWidth: 36
        implicitHeight: 36
        onClicked: cast.toggleMute()
        QQC.ToolTip.visible: hovered
        QQC.ToolTip.text: bar.muted ? "Unmute" : "Mute"
    }

    AccentSlider {
        id: volumeSlider
        Layout.fillWidth: true
        enabled: bar.ready
        from: 0
        to: 100
        onMoved: cast.setVolume(value)
    }

    QQC.Label {
        Layout.minimumWidth: Kirigami.Units.gridUnit * 2.5
        horizontalAlignment: Text.AlignRight
        color: Ember.textDim
        font.pointSize: Kirigami.Theme.defaultFont.pointSize * 0.9
        text: (bar.ready ? bar.device.volume : 0) + "%"
    }

    Binding {
        target: volumeSlider
        property: "value"
        value: bar.ready ? bar.device.volume : 0
        when: !volumeSlider.pressed
        restoreMode: Binding.RestoreBindingOrValue
    }
}