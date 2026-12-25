import QtQuick
import QtQuick.Templates as T
import "../theme"

// kind: primary (one per screen), glass, quiet, danger.
// blockedReason: the button stays reachable, looks disabled and says why.
T.Button {
    id: root
    property string kind: "glass"
    property string iconName: ""
    property bool directional: false
    property bool iconLast: false
    property string tip: ""
    property string blockedReason: ""
    property int tall: 40
    property bool busy: false
    readonly property bool blocked: blockedReason !== "" || busy
    readonly property color ink: blocked ? (kind === "primary" ? Theme.textSoft : Theme.textFaint) : kind === "primary" ? Theme.accentInk : kind === "danger" ? Theme.bad : Theme.text
    signal triggered()

    implicitHeight: tall
    implicitWidth: Math.max(tall, row.implicitWidth + leftPadding + rightPadding)
    leftPadding: tall >= 48 ? 24 : tall >= 38 ? 16 : 12
    rightPadding: leftPadding
    font.family: Theme.face(text, false)
    font.pixelSize: tall >= 48 ? 16 : Theme.body
    font.weight: kind === "primary" ? Font.DemiBold : Font.Medium
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: text || tip
    Accessible.description: blockedReason || tip
    Keys.onReturnPressed: click()
    Keys.onEnterPressed: click()
    onClicked: blocked ? hint.now() : triggered()
    scale: pressed && !blocked ? 0.985 : 1
    Behavior on scale { NumberAnimation { duration: 90 } }

    HoverTip { id: hint; text: root.blockedReason || root.tip; active: root.hovered || root.visualFocus }

    contentItem: Item {
        implicitWidth: row.implicitWidth
        Row {
            id: row
            anchors.centerIn: parent
            spacing: root.tall >= 48 ? 11 : 8
            layoutDirection: root.iconLast ? Qt.RightToLeft : Qt.LeftToRight
            Icon {
                id: glyph
                visible: root.iconName !== "" || root.busy
                name: root.busy ? "loader-circle" : root.iconName
                size: root.tall >= 48 ? 21 : 18
                tone: root.ink
                stroke: root.kind === "primary" ? "2" : "1.75"
                directional: root.directional
                anchors.verticalCenter: parent.verticalCenter
                RotationAnimation on rotation { running: root.busy; from: 0; to: 360; duration: 1100; loops: Animation.Infinite; onRunningChanged: if (!running) glyph.rotation = 0 }
            }
            AppText {
                visible: root.text !== ""
                text: root.text
                font: root.font
                color: root.ink
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }
    background: Rectangle {
        id: plate
        radius: root.tall >= 48 ? 15 : root.tall >= 38 ? Theme.r2 : 10
        readonly property bool solid: root.kind === "primary" && !root.blocked
        gradient: solid ? warm : null
        color: root.kind === "primary" ? (root.blocked ? Theme.fillHover : Theme.accent)
             : root.kind === "danger" ? Theme.alpha(Theme.bad, root.pressed ? 0.20 : root.hovered ? 0.14 : 0.07)
             : root.kind === "quiet" ? (root.pressed ? Theme.fillPress : root.hovered ? Theme.fill : "transparent")
             : root.blocked ? Theme.fill : root.pressed ? Theme.fillPress : root.hovered ? Theme.fillHover : Theme.fill
        border.width: root.kind === "glass" || root.kind === "danger" ? 1 : 0
        border.color: root.kind === "danger" ? Theme.alpha(Theme.bad, 0.28) : root.hovered && !root.blocked ? Theme.lineStrong : Theme.line
        Behavior on color { ColorAnimation { duration: Theme.quick } }
        Gradient {
            id: warm
            GradientStop { position: 0; color: Qt.lighter(Theme.accent, root.pressed ? 1.0 : root.hovered ? 1.16 : 1.08) }
            GradientStop { position: 1; color: root.pressed ? Qt.darker(Theme.accent, 1.12) : root.hovered ? Qt.lighter(Theme.accent, 1.04) : Qt.darker(Theme.accent, 1.04) }
        }
        Rectangle {     // light line on the upper rim
            visible: plate.solid
            anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: plate.radius * 0.8; rightMargin: plate.radius * 0.8; topMargin: 1 }
            height: 1
            color: Qt.rgba(1, 1, 1, 0.42)
        }
        FocusRing { control: root; around: plate.radius }
    }
}
