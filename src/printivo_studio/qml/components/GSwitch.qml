import QtQuick
import QtQuick.Templates as T
import "../theme"

T.Switch {
    id: root
    property string name: ""
    signal flipped(bool on)
    implicitWidth: 46
    implicitHeight: 28
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: name
    onToggled: flipped(checked)
    Keys.onReturnPressed: { toggle(); flipped(checked) }
    indicator: Rectangle {
        width: 46
        height: 28
        radius: 14
        color: root.checked ? Theme.accent : Theme.veil((root.hovered ? 0.17 : 0.12) * (Theme.light ? 1.6 : 1))
        border.width: 1
        border.color: root.checked ? Theme.accentHigh : Theme.line
        Behavior on color { ColorAnimation { duration: Theme.smooth } }
        Rectangle {
            x: 4 + root.visualPosition * 18
            y: 4
            width: 20
            height: 20
            radius: 10
            color: root.checked || Theme.light ? "#fffdfa" : "#cfcac4"
            Behavior on x { enabled: !root.pressed; NumberAnimation { duration: Theme.smooth; easing.type: Easing.OutCubic } }
        }
        FocusRing { control: root; around: 14 }
    }
}
