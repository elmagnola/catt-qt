import QtQuick
import QtQuick.Controls as QQC
import org.kde.kirigami as Kirigami

// Text-labelled console action, with the same subtle surface as input
// controls. Only the primary cast action uses the ember accent.
QQC.Button {
    id: control

    property bool prominent: false

    display: QQC.AbstractButton.TextOnly
    implicitHeight: 40
    padding: Kirigami.Units.largeSpacing
    hoverEnabled: true

    background: Rectangle {
        radius: 8
        color: !control.enabled
               ? Ember.surface
               : control.down
                 ? (control.prominent ? Ember.accentPressed : Ember.controlPressed)
                 : control.hovered
                   ? (control.prominent ? Ember.accentHover : Ember.controlHover)
                   : control.prominent ? Ember.accent : Ember.control
        border.width: control.activeFocus ? 2 : (control.prominent ? 0 : 1)
        border.color: control.activeFocus ? Ember.accent : Ember.border

        Behavior on color { ColorAnimation { duration: 100 } }
    }

    contentItem: QQC.Label {
        text: control.text
        color: control.enabled
               ? (control.prominent ? Ember.accentText : Ember.text)
               : Ember.textDisabled
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
}
