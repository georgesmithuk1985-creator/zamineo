import QtQuick
import QtQuick.Effects
import "../theme"

// Glass with a soft shadow. Children go on top of it.
Item {
    id: root
    default property alias content: holder.data
    property alias radius: glass.radius
    property alias tint: glass.tint
    property alias glow: glass.glow
    property alias edge: glass.edge
    property alias src: glass.src
    property bool shadow: true

    RectangularShadow {
        visible: root.shadow
        anchors.fill: glass
        radius: glass.radius
        offset.y: 14
        blur: 38
        spread: -6
        color: Qt.rgba(0, 0, 0, Theme.light ? 0.13 : 0.42)
        cached: true
    }
    Glass { id: glass; anchors.fill: parent }
    Item { id: holder; anchors.fill: parent }
}
