pragma ComponentBehavior: Bound
import QtQuick
import "../theme"

// Short messages from the controller, newest at the bottom.
Column {
    id: root
    spacing: 10
    z: 100
    ListModel { id: queue }
    function push(kind, text) {
        if (queue.count > 3) queue.remove(0)
        queue.append({ kind: kind, text: text })
    }
    Connections { target: app; function onToast(kind, text) { root.push(kind, text) } }
    Connections { target: Ui; function onSay(kind, text) { root.push(kind, text) } }
    move: Transition { NumberAnimation { properties: "y"; duration: Theme.smooth; easing.type: Easing.OutCubic } }
    add: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.smooth } }
    Repeater {
        model: queue
        Item {
            id: toast
            required property int index
            required property string kind
            required property string text
            anchors.horizontalCenter: parent ? parent.horizontalCenter : undefined
            width: Math.min(560, label.implicitWidth + 104)
            height: Math.max(52, label.implicitHeight + 26)
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
            GlassPanel { anchors.fill: parent; radius: 16; tint: Theme.note }
            Icon {
                id: glyph
                name: toast.kind === "error" ? "circle-x" : toast.kind === "warning" ? "triangle-alert" : toast.kind === "success" ? "circle-check" : "info"
                tone: Theme.tone(toast.kind)
                anchors { left: parent.left; leftMargin: 18; verticalCenter: parent.verticalCenter }
            }
            AppText {
                id: label
                text: Fmt.t(toast.text)
                wrapMode: Text.Wrap
                elide: Text.ElideNone
                anchors { left: glyph.right; leftMargin: 12; right: close.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
            }
            GIconButton { objectName: "toast_close_" + toast.index; id: close; side: 32; glyph: 16; iconName: "x"; tip: Store.s.close; anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter } onTriggered: queue.remove(toast.index) }
            HoverHandler { id: over }
            Timer { interval: toast.kind === "error" ? 9000 : toast.kind === "warning" ? 7000 : 4500; running: !over.hovered; onTriggered: queue.remove(toast.index) }
        }
    }
}
