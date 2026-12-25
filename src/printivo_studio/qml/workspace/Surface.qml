import QtQuick
import "../theme"

// Draws one view of a picture source, see picture.frag for the modes.
ShaderEffect {
    property var src
    property real aspect: 16 / 9            // of one tile
    property real radius: 14
    property real tiles: 1
    property real mode: 0
    property real split: 0.5
    property real zoom: 1
    property real shade: 0
    property real inset: 0
    property point pan: Qt.point(0, 0)
    readonly property size size: Qt.size(width, height)
    readonly property real own: width / Math.max(1, height)
    readonly property point crop: aspect > own ? Qt.point(own / aspect, 1) : Qt.point(1, aspect / own)
    fragmentShader: "../shaders/picture.frag.qsb"
    supportsAtlasTextures: false
}
