import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import "../theme"
import "../components"

// Collapsible group of the inspector.
ColumnLayout {
    id: root
    property string key: ""
    property string title: ""
    property string iconName: ""
    property bool open: false
    property bool touched: false
    default property alias body: inside.data
    Layout.fillWidth: true
    spacing: 0
    T.Button {
        objectName: "group_" + root.key
        id: head
        Layout.fillWidth: true
        implicitHeight: 46
        hoverEnabled: true
        focusPolicy: Qt.StrongFocus
        Accessible.name: root.title
        Keys.onReturnPressed: click()
        onClicked: root.open = !root.open
        background: Rectangle { radius: 10; color: head.hovered ? Theme.fill : "transparent"; anchors.fill: parent; anchors.leftMargin: -8; anchors.rightMargin: -8; FocusRing { control: head; around: 10 } }
        contentItem: RowLayout {
            spacing: 11
            Icon { name: root.iconName; size: 18; tone: root.open ? Theme.accentHigh : Theme.textSoft }
            AppText { text: root.title; size: Theme.strong; font.weight: Font.Medium; Layout.fillWidth: true }
            Rectangle { visible: root.touched; implicitWidth: 7; implicitHeight: 7; radius: 4; color: Theme.accent }
            Icon { name: "chevron-down"; size: 17; tone: Theme.textFaint; rotation: root.open ? 180 : 0; Behavior on rotation { NumberAnimation { duration: Theme.smooth } } }
        }
    }
    Item {
        Layout.fillWidth: true
        implicitHeight: root.open ? inside.implicitHeight + 20 : 0
        clip: true
        visible: implicitHeight > 0
        Behavior on implicitHeight { NumberAnimation { duration: Theme.smooth; easing.type: Easing.OutCubic } }
        ColumnLayout { id: inside; anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: 6 } spacing: 12 }
    }
    Divider {}
}
