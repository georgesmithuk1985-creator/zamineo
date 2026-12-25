pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Templates as T
import "../theme"

// options: [{key, label, icon, tip, blocked}]
Item {
    id: root
    property var options: []
    property var current
    property int tall: 38
    property bool stretch: false
    property bool latin: false          // pictures and time read left to right in every language
    property string name: ""
    readonly property bool flipped: !latin && Store.rtl
    signal picked(var key)

    implicitHeight: tall
    implicitWidth: row.implicitWidth + 6
    Accessible.role: Accessible.Grouping
    Accessible.name: name
    LayoutMirroring.enabled: flipped
    LayoutMirroring.childrenInherit: true

    Rectangle {
        anchors.fill: parent
        radius: Theme.r2
        color: Theme.sink(0.26)
        border.width: 1
        border.color: Theme.fill
    }
    readonly property int at: options.findIndex(o => o.key === current)
    property Item chosen: at >= 0 && at < buttons.count ? buttons.itemAt(at) : null
    Rectangle {
        visible: !!root.chosen
        x: root.chosen ? row.x + root.chosen.x : 0
        y: 3
        width: root.chosen ? root.chosen.width : 0
        height: root.height - 6
        radius: Theme.r2 - 3
        color: Theme.plate
        border.width: 1
        border.color: Theme.track
        Behavior on x { enabled: slide.running; NumberAnimation { duration: Theme.smooth; easing.type: Easing.OutCubic } }
        Behavior on width { enabled: slide.running; NumberAnimation { duration: Theme.smooth; easing.type: Easing.OutCubic } }
    }
    Timer { id: slide; interval: 320 }     // animate only right after a choice, not while the layout settles

    Row {
        id: row
        anchors { left: parent.left; leftMargin: 3 }
        y: 3
        height: root.height - 6
        Repeater {
            id: buttons
            model: root.options.length
            T.AbstractButton {
                id: cell
                objectName: root.objectName + "_" + option.key
                required property int index
                readonly property var option: root.options[index] || ({})
                readonly property bool on: option.key === root.current
                readonly property string reason: option.blocked || ""
                height: row.height
                width: root.stretch ? (root.width - 6) / Math.max(1, root.options.length) : inside.implicitWidth + 26
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                Accessible.name: option.label || option.tip || ""
                Accessible.role: Accessible.RadioButton
                Accessible.checked: on
                Keys.onReturnPressed: click()
                Keys.onEnterPressed: click()
                Keys.onLeftPressed: move(root.flipped ? 1 : -1)
                Keys.onRightPressed: move(root.flipped ? -1 : 1)
                function move(step) {
                    const next = buttons.itemAt(index + step)
                    if (next) { next.forceActiveFocus(Qt.TabFocusReason); next.click() }
                }
                onClicked: { if (reason) hint.now(); else { slide.restart(); root.picked(option.key) } }
                HoverTip { id: hint; text: cell.reason || cell.option.tip || ""; active: cell.hovered }
                Row {
                    id: inside
                    anchors.centerIn: parent
                    spacing: 7
                    opacity: cell.reason ? 0.45 : 1
                    Icon {
                        visible: !!cell.option.icon
                        name: cell.option.icon || ""
                        size: 17
                        tone: cell.on ? Theme.accentHigh : Theme.textSoft
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    AppText {
                        visible: !!cell.option.label
                        text: cell.option.label || ""
                        size: root.tall < 34 ? Theme.small : Theme.body
                        font.weight: Font.Medium
                        color: cell.on || cell.hovered ? Theme.text : Theme.textSoft
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
                FocusRing { control: cell; around: Theme.r2 - 6; anchors.margins: 0 }
            }
        }
    }
}
