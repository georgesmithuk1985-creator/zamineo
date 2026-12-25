import QtQuick
import "../theme"

// Small state label with a coloured dot. solid: readable on top of a picture.
Rectangle {
    id: root
    property string text: ""
    property color tone: Theme.calm
    property bool solid: false
    property string iconName: ""
    implicitWidth: inside.implicitWidth + (solid ? 20 : 0)
    implicitHeight: solid ? 28 : 22
    radius: 14
    color: solid ? Theme.alpha(Theme.picturePlate, 0.78) : "transparent"
    Row {
        id: inside
        anchors.centerIn: parent
        spacing: 7
        Rectangle { visible: root.iconName === ""; width: 7; height: 7; radius: 4; color: root.solid ? Theme.overPicture(root.tone) : root.tone; anchors.verticalCenter: parent.verticalCenter }
        Icon { visible: root.iconName !== ""; name: root.iconName; size: 15; tone: root.solid ? Theme.overPicture(root.tone) : root.tone; anchors.verticalCenter: parent.verticalCenter }
        AppText { text: root.text; size: Theme.small; color: root.solid ? Theme.onPicture : Theme.textSoft; anchors.verticalCenter: parent.verticalCenter }
    }
}
