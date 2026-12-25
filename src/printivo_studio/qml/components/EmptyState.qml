import QtQuick
import "../theme"

Column {
    id: root
    property string iconName: ""
    property string title: ""
    property string text: ""
    property string action: ""
    property string actionIcon: ""
    signal triggered()
    width: 440
    spacing: 10
    Item {
        anchors.horizontalCenter: parent.horizontalCenter
        width: 84
        height: 84
        Rectangle { anchors.fill: parent; radius: 42; color: Theme.fill; border.width: 1; border.color: Theme.line }
        Icon { anchors.centerIn: parent; name: root.iconName; size: 34; tone: Theme.textSoft; stroke: "1.4" }
    }
    Item { width: 1; height: 4 }
    AppText { width: parent.width; text: root.title; size: Theme.heading; strong: true; horizontalAlignment: Text.AlignHCenter }
    AppText { width: parent.width; text: root.text; color: Theme.textSoft; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter }
    Item { width: 1; height: 6 }
    GButton { objectName: "empty_action"; visible: root.action !== ""; anchors.horizontalCenter: parent.horizontalCenter; text: root.action; iconName: root.actionIcon; kind: "primary"; tall: 44; onTriggered: root.triggered() }
}
