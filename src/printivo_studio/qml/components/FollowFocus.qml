import QtQuick

// Keyboard users: a scrolling area moves by itself when Tab reaches a control outside the visible part.
Item {
    id: root
    required property Flickable area
    readonly property Item focused: Window.activeFocusItem
    onFocusedChanged: if (focused) soon.restart()
    Timer {
        id: soon
        interval: 1
        onTriggered: {
            const item = root.focused
            if (!item || item.visualFocus !== true) return
            let up = item
            while (up && up !== root.area.contentItem) up = up.parent
            if (!up) return
            const y = item.mapToItem(root.area.contentItem, 0, 0).y, free = 16
            const last = Math.max(root.area.originY, root.area.originY + root.area.contentHeight - root.area.height)
            if (y - free < root.area.contentY) root.area.contentY = Math.max(root.area.originY, y - free)
            else if (y + item.height + free > root.area.contentY + root.area.height) root.area.contentY = Math.min(last, y + item.height + free - root.area.height)
        }
    }
}
