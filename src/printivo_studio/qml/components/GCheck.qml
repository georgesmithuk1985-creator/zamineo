import QtQuick
import QtQuick.Templates as T
import "../theme"

T.CheckBox {
    id: root
    implicitWidth: contentItem.implicitWidth + leftPadding + rightPadding
    implicitHeight: Math.max(28, contentItem.implicitHeight)
    leftPadding: mirrored ? 0 : 36
    rightPadding: mirrored ? 36 : 0
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: text
    Keys.onReturnPressed: toggle()
    indicator: Rectangle {
        x: root.mirrored ? root.width - width : 0
        y: 2
        width: 24
        height: 24
        radius: 8
        color: root.checked ? Theme.accent : root.hovered ? Theme.fillHover : Theme.fill
        border.width: 1
        border.color: root.checked ? Theme.accentHigh : Theme.lineStrong
        Behavior on color { ColorAnimation { duration: Theme.quick } }
        Icon { anchors.centerIn: parent; name: "check"; size: 16; stroke: "3"; tone: Theme.accentInk; visible: root.checked }
        FocusRing { control: root; around: 8 }
    }
    contentItem: AppText { text: root.text; wrapMode: Text.Wrap; elide: Text.ElideNone }
}
