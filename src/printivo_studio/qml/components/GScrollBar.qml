import QtQuick
import QtQuick.Templates as T
import "../theme"

T.ScrollBar {
    id: root
    implicitWidth: 10
    implicitHeight: 10
    minimumSize: 0.08
    visible: size < 1.0
    padding: 2
    contentItem: Rectangle {
        implicitWidth: 6
        implicitHeight: 6
        radius: 3
        color: root.pressed ? Theme.textFaint : Theme.veil(root.hovered ? 0.30 : 0.16)
        Behavior on color { ColorAnimation { duration: Theme.quick } }
    }
}
