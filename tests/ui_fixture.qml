import QtQuick

// Offline UI fixture. It implements the existing QML-facing manager/device
// surface without discovery, sockets, subprocesses or the user's settings.
QtObject {
    id: cast

    property var settings: ({
        "window_width": 460, "window_height": 780,
        "seek_step_seconds": 10
    })
    property var devices: [{ "name": "Test Chromecast" }]
    property int count: 1
    property int currentIndex: 0
    property bool busy: false
    property string message: ""
    property string sourceText: "https://example.invalid/video.mp4"
    property int castMode: 1
    property bool castTranscode: true
    property int relayBufferSeconds: 30
    property bool relayVerbose: false
    property bool castNoSubs: false
    property bool castForceDefault: false
    property bool castRandom: false
    property int castSeekTo: 0
    property string castTitle: ""
    property int liveFps: 30
    property string liveAudioSource: "default_output"
    property bool liveRestorePortal: false
    property string relayLog: ""
    property int castCount: 0
    property int browseCount: 0
    property double lastRelativeSeek: 0
    property var current: QtObject {
        property string deviceId: "offline-test-device"
        property string title: "UI verification"
        property string subtitle: "Layout and transport controls"
        property string previewSource: ""
        property bool idle: false
        property bool playing: true
        property bool live: false
        property bool seekable: true
        property bool hasQueue: true
        property double position: 180
        property double duration: 900
        property string positionText: "3:00"
        property string durationText: "15:00"
        property int volume: 65
        property bool muted: false
        property bool busy: false
        property string message: ""
        property int activeAudioTrack: 0
        property int activeSubtitleTrack: -1
        property bool trackControlAvailable: true
        property var audioTracks: [
            {"id": 0, "name": "English", "supported": true},
            {"id": 1, "name": "Commentary", "supported": true}
        ]
        property var subtitleTracks: [
            {"id": 0, "name": "English", "supported": true}
        ]
        property int supportedSubtitleTrackCount: 1
        property var details: ({})
        property double lastSeek: -1

        signal changed()
    }

    signal castFormChanged()

    function seekRelative(delta) { lastRelativeSeek = delta; }
    function seekTo(seconds) {
        // CastDevice.seekTo() updates playback position optimistically before
        // sending the receiver command. Preserve that behavior in the fixture.
        current.lastSeek = seconds;
        current.position = seconds;
        current.positionChanged();
    }
    function browseMediaFile() { browseCount += 1; }
    function playPause() {}
    function stop() {}
    function queuePrev() {}
    function queueNext() {}
    function setVolume(volume) {}
    function toggleMute() {}
    function rescan() {}
    function selectDevice(index) {}
    function setAudioTrack(index) {}
    function setSubtitle(index) {}
    function cast() { castCount += 1; }
    function castLive() {}
    function clearRelayLog() {}
    function addHost(host) {}
    function reboot() {}
    function saveState() {}
    function restoreState() {}
}
