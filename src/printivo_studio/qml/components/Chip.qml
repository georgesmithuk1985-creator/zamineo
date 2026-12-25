import QtQuick
import QtQuick.Templates as T
import "../theme"

// A filter that can be switched on.
T.Button {
    id: root
    property string iconName: ""
    property bool on: false
    property string note: ""
    signal triggered()
    implicitHeight: 34
    implicitWidth: inside.implicitWidth + 28
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: text
    Accessible.checked: on
    Keys.onReturnPressed: click()
    onClicked: triggered()
    contentItem: Item {
        Row {
            id: inside
            anchors.centerIn: parent
            spacing: 7
            Icon { visible: root.iconName !== ""; name: root.iconName; size: 16; tone: root.on ? Theme.accentHigh : Theme.textSoft; anchors.verticalCenter: parent.verticalCenter }
            AppText { text: root.text; font.weight: Font.Medium; color: root.on ? Theme.accentHigh : root.hovered ? Theme.text : Theme.textSoft; anchors.verticalCenter: parent.verticalCenter }
            AppText { visible: root.note !== ""; text: root.note; size: Theme.small; color: Theme.textFaint; anchors.verticalCenter: parent.verticalCenter }
        }
    }
    background: Rectangle {
        radius: 17
        color: root.on ? Theme.accentFill : root.hovered ? Theme.fill : "transparent"
        border.width: 1
        border.color: root.on ? Theme.accentLine : Theme.line
        Behavior on color { ColorAnimation { duration: Theme.quick } }
        FocusRing { control: root; around: 17 }
    }
}
