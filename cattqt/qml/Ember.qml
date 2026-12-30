pragma Singleton

import QtQuick

// "Ember" palette singleton: warm charcoal surfaces, amber accent.
// Kirigami.Theme attached overrides proved unreliable across the
// pageStack, so colors are read from here explicitly instead.
QtObject {
    readonly property color background: "#15171c"
    readonly property color surface: "#1f232b"
    readonly property color surfaceDim: "#101216"
    readonly property color text: "#e9e6e1"
    readonly property color textDim: "#9a9da4"
    readonly property color textDisabled: "#6b6e75"
    readonly property color accent: "#f0a13c"
    readonly property color accentDim: "#c98733"
    readonly property color accentText: "#221806"
    readonly property color groove: "#3a3f4a"
    readonly property color shadow: Qt.rgba(0, 0, 0, 0.35)
}