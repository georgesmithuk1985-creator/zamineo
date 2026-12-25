import QtQuick
import "../theme"

Rectangle {
    property Item control: parent
    property real around: Theme.r2
    anchors.fill: parent
    anchors.margins: -3
    radius: around + 3
    color: "transparent"
    border.width: 2
    border.color: Theme.accentHigh
    visible: !!control && control.visualFocus === true
}
