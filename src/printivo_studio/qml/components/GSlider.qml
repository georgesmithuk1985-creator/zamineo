import QtQuick
import QtQuick.Templates as T
import "../theme"

T.Slider {
    id: root
    property bool bipolar: false
    property string name: ""
    implicitWidth: 160
    implicitHeight: 26
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: name
    readonly property real zero: to > from ? (0 - from) / (to - from) : 0
    readonly property real origin: bipolar ? (mirrored ? 1 - zero : zero) : (mirrored ? 1 : 0)
    background: Item {
        implicitHeight: 26
        Rectangle {
            id: track
            anchors.verticalCenter: parent.verticalCenter
            LayoutMirroring.enabled: false
            x: 8
            width: parent.width - 16
            height: 4
            radius: 2
            color: Theme.track
            Rectangle {
                height: 4
                radius: 2
                x: Math.min(root.origin, root.visualPosition) * track.width
                width: Math.abs(root.visualPosition - root.origin) * track.width
                color: root.enabled ? Theme.accent : Theme.textFaint
            }
            Rectangle { visible: root.bipolar; x: root.origin * track.width - 1; y: -3; width: 2; height: 10; radius: 1; color: Theme.lineStrong }
        }
    }
    handle: Rectangle {
        x: root.visualPosition * (root.width - 16)
        y: (root.height - 16) / 2
        width: 16
        height: 16
        radius: 8
        color: root.pressed ? Qt.lighter(Theme.knob, 1.12) : Theme.knob
        border.width: root.visualFocus ? 3 : 0
        border.color: Theme.accentHigh
        scale: root.pressed ? 1.12 : root.hovered ? 1.06 : 1
        Behavior on scale { NumberAnimation { duration: 100 } }
    }
}
