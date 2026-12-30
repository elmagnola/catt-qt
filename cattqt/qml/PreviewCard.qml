import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.ShadowedRectangle {
    id: card
    radius: 14
    shadow.size: 6
    shadow.color: Ember.shadow
    color: Ember.surfaceDim
    implicitHeight: 280

    readonly property var device: cast.current

    Image {
        id: previewImage
        anchors.fill: parent
        anchors.margins: Kirigami.Units.smallSpacing
        source: card.device ? card.device.previewSource : ""
        fillMode: Image.PreserveAspectFit
        asynchronous: true
        cache: false
        visible: status === Image.Ready
    }

    Kirigami.Icon {
        anchors.centerIn: parent
        visible: !previewImage.visible
        source: card.device && !card.device.idle ? "media-playback-start" : "video-television"
        implicitWidth: 84
        implicitHeight: 84
        color: Ember.textDim
        opacity: 0.3
    }

    QQC.Label {
        anchors.centerIn: parent
        visible: cast.count === 0 && !cast.busy
        width: parent.width - Kirigami.Units.gridUnit * 2
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        text: "No Chromecast devices found.\nUse “Add device by IP” in the menu to connect to one directly."
        color: Ember.textDim
    }

    Rectangle {
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        height: titleColumn.height + Kirigami.Units.largeSpacing * 2
        visible: card.device !== null
        radius: card.radius
        gradient: Gradient {
            GradientStop {
                position: 0.0
                color: "transparent"
            }
            GradientStop {
                position: 1.0
                color: Qt.rgba(0, 0, 0, 0.78)
            }
        }

        ColumnLayout {
            id: titleColumn
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: Kirigami.Units.largeSpacing
            spacing: 2

            QQC.Label {
                Layout.fillWidth: true
                text: card.device ? card.device.title : ""
                color: "white"
                font.bold: true
                font.pointSize: Kirigami.Theme.defaultFont.pointSize * 1.15
                elide: Text.ElideRight
            }

            QQC.Label {
                Layout.fillWidth: true
                visible: text.length > 0
                text: card.device ? card.device.subtitle : ""
                color: "white"
                opacity: 0.75
                elide: Text.ElideRight
            }
        }
    }
}