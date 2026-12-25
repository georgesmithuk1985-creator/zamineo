import QtQuick
import "../theme"

Rectangle {
    id: root
    property real value: 0
    property color tone: Theme.accent
    implicitHeight: 6
    implicitWidth: 120
    radius: height / 2
    color: Theme.track
    Rectangle {
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
        width: Math.max(root.value > 0 ? height : 0, Math.min(1, root.value) * parent.width)
        radius: parent.radius
        color: root.tone
        Behavior on width { NumberAnimation { duration: Theme.smooth } }
    }
}
