pragma ComponentBehavior: Bound
import QtQuick
import "../theme"
import "../components"

// One timeline for every view. Coloured marks: suspicious moments. Always left to right.
Item {
    id: root
    property var core
    property var marks: []                  // Store.issues
    property int range: 0                   // ms highlighted after the playhead (what a short preview will cover)
    signal jumped(int frame)
    implicitHeight: 44
    LayoutMirroring.enabled: false
    LayoutMirroring.childrenInherit: true
    activeFocusOnTab: true
    Accessible.role: Accessible.Slider
    Accessible.name: Store.s.timeline
    Keys.onLeftPressed: core.stepBy(-1)
    Keys.onRightPressed: core.stepBy(1)
    Keys.onSpacePressed: core.toggle()
    readonly property real inner: width - 16
    function xOf(ms) { return 8 + (core.duration > 0 ? ms / core.duration : 0) * inner }

    Rectangle {
        id: track
        x: 8
        y: 24
        width: root.inner
        height: 6
        radius: 3
        color: Theme.track
        Rectangle { visible: root.range > 0; x: root.xOf(root.core.position) - 8; y: -5; height: 16; radius: 5; width: Math.max(4, Math.min(root.range, root.core.duration - root.core.position) / Math.max(1, root.core.duration) * root.inner); color: Theme.accentFill; border.width: 1; border.color: Theme.accentLine }
        Rectangle { height: 6; radius: 3; width: root.xOf(root.core.position) - 8; color: root.range > 0 ? Theme.veil(0.30) : Theme.accent }
    }
    Repeater {
        model: root.marks.length
        Rectangle {
            required property int index
            readonly property var mark: root.marks[index] || ({})
            visible: root.core.holds(mark.frame) && mark.status === "open"
            x: root.xOf((mark.frame - root.core.startFrame) / root.core.fps * 1000) - 2
            y: 9
            width: Math.max(5, ((mark.end_frame || mark.frame) - mark.frame) / root.core.fps * 1000 / Math.max(1, root.core.duration) * root.inner)
            height: 9
            radius: 2.5
            color: Theme.severity(mark.severity)
        }
    }
    Rectangle {
        id: head
        x: root.xOf(root.core.position) - 8
        y: 19
        width: 16
        height: 16
        radius: 8
        color: area.pressed ? Qt.lighter(Theme.knob, 1.12) : Theme.knob
        border.width: root.activeFocus ? 3 : 0
        border.color: Theme.accentHigh
    }
    MouseArea {
        objectName: "player_timeline"
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        function at(x) { return Math.max(0, Math.min(1, (x - 8) / root.inner)) * root.core.duration }
        onPressed: mouse => { root.forceActiveFocus(); root.core.seekMs(at(mouse.x)) }
        onPositionChanged: mouse => { if (pressed) root.core.seekMs(at(mouse.x)) }
    }
    Rectangle {
        visible: area.containsMouse && root.core.ready
        width: when.implicitWidth + 16
        height: 24
        radius: 7
        color: Theme.raised
        border.width: 1
        border.color: Theme.lineStrong
        x: Math.max(0, Math.min(root.width - width, area.mouseX - width / 2))
        y: -18
        AppText { id: when; anchors.centerIn: parent; size: Theme.small; text: Fmt.clock(root.core.startFrame / root.core.fps + area.at(area.mouseX) / 1000, true) }
    }
}
