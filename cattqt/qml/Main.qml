import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.ApplicationWindow {
    id: root
    objectName: "mainWindow"

    title: "Cast All The Things"
    width: cast.settings.window_width
    height: cast.settings.window_height
    minimumWidth: 400
    minimumHeight: 560

    // Centre the toolbar actions: with an empty page title the default
    // right-justification left a large dead gap on the left and made the
    // few controls look stranded at the window edge. (Any non-right
    // alignment hides the title, which is intentionally empty here.)
    pageStack.globalToolBar.toolbarActionAlignment: Qt.AlignHCenter

    // A fixed player layout, not a scrolling document: the preview card
    // absorbs whatever vertical space the fixed rows leave. Using a plain
    // Page (rather than ScrollablePage) means no scrollbar is ever shown,
    // and the column simply flexes with the window.
    pageStack.initialPage: Kirigami.Page {
        id: page
        // The window titlebar already carries the app name; a second
        // header title just burned vertical space.
        title: ""

        background: Rectangle {
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#1a1d25" }
                GradientStop { position: 1.0; color: "#111318" }
            }
        }

        // Persistent status row: collapses to zero height when empty.
        header: QQC.Label {
            width: parent.width
            leftPadding: Kirigami.Units.gridUnit
            rightPadding: Kirigami.Units.gridUnit
            visible: cast.message.length > 0
            text: cast.message
            elide: Text.ElideRight
            color: Ember.textDim
            font.pointSize: Kirigami.Theme.defaultFont.pointSize * 0.9
        }

        actions: [
            Kirigami.Action {
                text: "Rescan"
                icon.name: "view-refresh"
                enabled: !cast.busy
                onTriggered: cast.rescan()
            },
            Kirigami.Action {
                text: "Device"
                icon.name: "help-about"
                onTriggered: infoSheet.open()
            },
            Kirigami.Action {
                objectName: "audioAction"
                text: "Audio"
                icon.name: "audio-card"
                enabled: cast.current !== null
                         && cast.current.trackControlAvailable
                         && cast.current.audioTracks.length > 1
                onTriggered: audioSheet.open()
            },
            Kirigami.Action {
                objectName: "subtitlesAction"
                text: "Subtitles"
                icon.name: "view-subtitle"
                enabled: cast.current !== null
                         && cast.current.supportedSubtitleTrackCount > 0
                onTriggered: subtitlesSheet.open()
            },
            // Secondary commands belong to Kirigami's one automatic overflow
            // menu. A nested "More" action would add a second menu depth.
            Kirigami.Action {
                text: "Relay output"
                icon.name: "view-list-text"
                displayHint: Kirigami.DisplayHint.AlwaysHide
                onTriggered: logSheet.open()
            },
            Kirigami.Action {
                text: "Add device by IP"
                icon.name: "list-add"
                displayHint: Kirigami.DisplayHint.AlwaysHide
                onTriggered: addHostSheet.open()
            },
            Kirigami.Action {
                text: "Reboot device"
                icon.name: "system-reboot"
                displayHint: Kirigami.DisplayHint.AlwaysHide
                enabled: cast.current !== null
                onTriggered: cast.reboot()
            },
            Kirigami.Action {
                text: "Save state"
                icon.name: "document-save"
                displayHint: Kirigami.DisplayHint.AlwaysHide
                enabled: cast.current !== null
                onTriggered: cast.saveState()
            },
            Kirigami.Action {
                text: "Restore state"
                icon.name: "document-revert"
                displayHint: Kirigami.DisplayHint.AlwaysHide
                enabled: cast.current !== null
                onTriggered: cast.restoreState()
            }
        ]

        ColumnLayout {
            // Fill the page's content area; Kirigami's page padding already
            // supplies the outer margins.
            anchors.fill: parent
            spacing: Kirigami.Units.largeSpacing

            DeviceBar {
                id: deviceBar
                Layout.fillWidth: true
                Layout.topMargin: Kirigami.Units.smallSpacing
            }

            PreviewCard {
                Layout.fillWidth: true
                // Grow into whatever viewport space the fixed rows leave,
                // so an idle window has no dead zone and no scrollbar.
                Layout.fillHeight: true
                Layout.minimumHeight: 160
            }

            // One console card for playback, volume and casting: the
            // previous stacked rows read as unrelated fragments.
            Kirigami.ShadowedRectangle {
                id: consoleCard
                Layout.fillWidth: true
                radius: 14
                color: Ember.surface
                shadow.size: 6
                shadow.color: Ember.shadow
                // ShadowedRectangle has no implicit content sizing, and
                // bottom-anchoring the column against it would loop.
                implicitHeight: consoleColumn.implicitHeight
                                + 2 * Kirigami.Units.largeSpacing

                ColumnLayout {
                    id: consoleColumn
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: Kirigami.Units.largeSpacing
                    spacing: Kirigami.Units.smallSpacing

                    TransportBar {
                        Layout.fillWidth: true
                    }

                    VolumeBar {
                        Layout.fillWidth: true
                    }

                    Kirigami.Separator {
                        Layout.fillWidth: true
                        Layout.topMargin: Kirigami.Units.smallSpacing
                        Layout.bottomMargin: Kirigami.Units.smallSpacing
                    }

                    CastBar {
                        Layout.fillWidth: true
                        onOptionsRequested: optionsSheet.open()
                    }
                }
            }
        }
    }

    TrackSheet {
        id: audioSheet
        objectName: "audioSheet"
        parent: root.overlay.parent
        title: "Audio tracks"
        tracks: cast.current ? cast.current.audioTracks : []
        activeTrack: cast.current ? cast.current.activeAudioTrack : -1
        showOff: false
        onTrackSelected: cast.setAudioTrack(trackId)
    }

    TrackSheet {
        id: subtitlesSheet
        objectName: "subtitlesSheet"
        parent: root.overlay.parent
        title: "Subtitles"
        tracks: cast.current ? cast.current.subtitleTracks : []
        activeTrack: cast.current ? cast.current.activeSubtitleTrack : -1
        showOff: true
        onTrackSelected: cast.setSubtitle(trackId)
    }

    InfoSheet {
        id: infoSheet
        parent: root.overlay.parent
    }

    OptionsSheet {
        id: optionsSheet
        objectName: "optionsSheet"
        parent: root.overlay.parent
        onLogRequested: {
            optionsSheet.close();
            logSheet.open();
        }
    }

    LogSheet {
        id: logSheet
        objectName: "logSheet"
        parent: root.overlay.parent
    }

    AddHostSheet {
        id: addHostSheet
        parent: root.overlay.parent
    }
}