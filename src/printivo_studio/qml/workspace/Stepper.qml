pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Templates as T
import "../theme"
import "../components"

Item {
    id: root
    implicitHeight: 40
    Row {
        id: row
        anchors.fill: parent
        Repeater {
            id: nodes
            model: 5
            T.AbstractButton {
                objectName: "step_" + number
                id: node
                required property int index
                readonly property int number: index + 1
                readonly property bool on: Store.step === number
                readonly property string reason: Store.stepBlocked(number)
                readonly property bool done: Store.stepDone(number) && !on
                width: index < 4 ? (root.width - nodes.lastWidth) / 4 : nodes.lastWidth
                height: 40
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                Accessible.name: Fmt.n(number) + ". " + name.text
                Accessible.description: reason
                Keys.onReturnPressed: click()
                onClicked: reason ? hint.now() : app.goStep(number)
                HoverTip { id: hint; text: node.reason; active: node.hovered; width: disc.width + name.width; anchors.fill: undefined; anchors.left: parent.left; height: 40 }
                Rectangle {
                    id: disc
                    width: 32
                    height: 32
                    radius: 16
                    anchors { left: parent.left; verticalCenter: parent.verticalCenter }
                    color: node.on ? Theme.accent : node.done ? Theme.accentFill : node.hovered && !node.reason ? Theme.fillHover : Theme.fill
                    border.width: 1
                    border.color: node.on ? Theme.accentHigh : node.done ? Theme.accentLine : Theme.line
                    Behavior on color { ColorAnimation { duration: Theme.smooth } }
                    AppText { visible: !node.done; anchors.centerIn: parent; text: Fmt.n(node.number); strong: true; color: node.on ? Theme.accentInk : node.reason ? Theme.textFaint : Theme.text; horizontalAlignment: Text.AlignHCenter }
                    Icon { visible: node.done; anchors.centerIn: parent; name: "check"; size: 16; stroke: "2.5"; tone: Theme.accentHigh }
                    FocusRing { control: node; around: 16 }
                }
                AppText {
                    id: name
                    anchors { left: disc.right; leftMargin: 11; verticalCenter: parent.verticalCenter }
                    text: Store.s["step_" + node.number]
                    size: Theme.strong
                    font.weight: node.on ? Font.DemiBold : Font.Normal
                    color: node.on ? Theme.text : node.reason ? Theme.textFaint : node.hovered ? Theme.text : Theme.textSoft
                    onImplicitWidthChanged: if (node.index === 4) nodes.lastWidth = implicitWidth + 44
                }
                Rectangle {
                    visible: node.index < 4
                    height: 1
                    anchors { left: name.right; leftMargin: 14; right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                    color: Store.stepDone(node.number) ? Theme.accentLine : Theme.line
                }
            }
            property real lastWidth: 120
        }
    }
}
