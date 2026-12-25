import QtQuick
import QtQuick.Templates as T
import "../theme"

T.Button {
    id: root
    property string iconName: ""
    property string tip: ""
    property string blockedReason: ""
    property bool directional: false
    property bool on: false
    property bool solid: false          // dark plate, for buttons that lie on a picture
    property color tone: on ? Theme.accentHigh : Theme.text
    property real side: 38
    property real glyph: 19
    readonly property bool blocked: blockedReason !== ""
    signal triggered()

    implicitWidth: side
    implicitHeight: side
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: tip
    Accessible.description: blockedReason
    Keys.onReturnPressed: click()
    Keys.onEnterPressed: click()
    onClicked: blocked ? hint.now() : triggered()

    HoverTip { id: hint; text: root.blockedReason || root.tip; active: root.hovered || root.visualFocus }
    contentItem: Item {
        Icon {
            anchors.centerIn: parent
            name: root.iconName
            size: root.glyph
            directional: root.directional
            tone: root.solid ? Theme.overPicture(root.tone) : root.blocked ? Theme.textFaint : root.tone
            opacity: root.blocked ? 0.55 : root.hovered || root.on || root.visualFocus ? 1 : 0.86
        }
    }
    background: Rectangle {
        id: plate
        radius: Math.min(width / 2, 11)
        color: root.solid ? Theme.alpha(Theme.picturePlate, root.hovered ? 0.82 : 0.62)
             : root.pressed && !root.blocked ? Theme.fillPress : root.hovered && !root.blocked ? Theme.fillHover : root.on ? Theme.accentFill : "transparent"
        border.width: root.solid ? 1 : 0
        border.color: Qt.rgba(1, 1, 1, 0.085)
        Behavior on color { ColorAnimation { duration: Theme.quick } }
        FocusRing { control: root; around: plate.radius }
    }
}
