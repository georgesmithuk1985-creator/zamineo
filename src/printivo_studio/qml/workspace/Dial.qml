import QtQuick
import "../theme"
import "../components"

// Light direction. 0 = from above, 90 = from the right, -90 = from the left. Same in both languages.
Item {
    id: root
    property real angle: 0
    property real power: 1
    signal turned(real angle)
    signal released()
    implicitWidth: 92
    implicitHeight: 92
    LayoutMirroring.enabled: false
    LayoutMirroring.childrenInherit: true
    activeFocusOnTab: true
    Accessible.role: Accessible.Dial
    Accessible.name: Store.s.light_angle
    function set(a) { a = Math.round(a); if (a > 180) a -= 360; if (a < -180) a += 360; root.turned(a) }
    Keys.onLeftPressed: { set(angle - 5); released() }
    Keys.onRightPressed: { set(angle + 5); released() }
    Rectangle { anchors.fill: parent; radius: width / 2; color: "transparent"; border.width: root.activeFocus ? 2 : 1; border.color: root.activeFocus ? Theme.accentHigh : Theme.line }
    ShaderEffect {
        anchors.fill: parent
        anchors.margins: 15
        property real angle: root.angle * Math.PI / 180
        property real power: root.power
        fragmentShader: "../shaders/dial.frag.qsb"
    }
    Rectangle {
        width: 16; height: 16; radius: 8
        color: Theme.accentHigh
        border.width: 3
        border.color: Theme.accentInk
        x: root.width / 2 - 8 + Math.sin(root.angle * Math.PI / 180) * (root.width / 2 - 2)
        y: root.height / 2 - 8 - Math.cos(root.angle * Math.PI / 180) * (root.height / 2 - 2)
    }
    MouseArea {
        objectName: "look_relight_angle"
        anchors.fill: parent
        anchors.margins: -8
        cursorShape: Qt.PointingHandCursor
        preventStealing: true
        function go(mouse) { root.set(Math.atan2(mouse.x - width / 2, height / 2 - mouse.y) * 180 / Math.PI) }
        onPressed: mouse => { root.forceActiveFocus(); go(mouse) }
        onPositionChanged: mouse => { if (pressed) go(mouse) }
        onReleased: root.released()
        onDoubleClicked: { root.turned(0); root.released() }
    }
}
