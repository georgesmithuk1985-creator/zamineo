import QtQuick
import "../theme"

// A sheet of glass: the blurred room behind it, a dark tint, a light line on the rim.
ShaderEffect {
    property real radius: Theme.r4
    property real sheen: 0.020
    property real edge: 0.115
    property color tint: Theme.glass
    property color glow: Theme.alpha(Theme.accent, 0)
    property var src: Ui.roomBlur
    readonly property size size: Qt.size(width, height)
    vertexShader: "../shaders/glass.vert.qsb"
    fragmentShader: "../shaders/glass.frag.qsb"
    supportsAtlasTextures: false
}
