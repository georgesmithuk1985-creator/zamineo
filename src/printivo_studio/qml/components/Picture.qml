import QtQuick
import QtQuick.Window
import "../theme"

// Cover-cropped picture with round corners.
Item {
    id: root
    property url source
    property real radius: Theme.r3
    property real shade: 0
    property real zoom: 1
    property string emptyIcon: "image"
    property alias status: img.status
    readonly property bool ready: img.status === Image.Ready

    Image {
        id: img
        visible: false
        source: root.source
        asynchronous: true
        mipmap: true
        sourceSize.width: Math.min(1920, Math.ceil(Math.max(root.width, 64) * Screen.devicePixelRatio / 160) * 160)
    }
    Rectangle {
        visible: !root.ready
        anchors.fill: parent
        radius: root.radius
        color: Theme.fill
        border.width: 1
        border.color: Theme.line
        Icon { anchors.centerIn: parent; name: root.emptyIcon; size: 26; tone: Theme.textFaint; visible: img.status !== Image.Loading }
    }
    ShaderEffect {
        visible: root.ready
        anchors.fill: parent
        property var src: img
        readonly property real ta: img.implicitWidth / Math.max(1, img.implicitHeight)
        readonly property real ia: width / Math.max(1, height)
        property real radius: root.radius
        property real tiles: 1
        property real mode: 0
        property real split: 1
        property real zoom: root.zoom
        property real shade: root.shade
        property real inset: 0
        readonly property size size: Qt.size(width, height)
        readonly property point crop: ta > ia ? Qt.point(ia / ta, 1) : Qt.point(1, ta / ia)
        readonly property point pan: Qt.point(0, 0)
        fragmentShader: "../shaders/picture.frag.qsb"
        supportsAtlasTextures: false
    }
}
