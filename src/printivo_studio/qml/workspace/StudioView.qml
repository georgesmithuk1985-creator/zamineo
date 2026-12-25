import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// Step 2: the chosen studio, large. When the cut-out already exists, the presenter stands in it.
Item {
    id: root
    readonly property var item: Store.background
    readonly property bool together: Store.still !== ""
    readonly property real w: Math.min(width, (height - 58) * 16 / 9)
    Picture {
        id: pic
        width: root.w
        height: root.w * 9 / 16
        anchors.horizontalCenter: parent.horizontalCenter
        y: Math.max(0, (root.height - 58 - height) / 2)
        radius: 16
        emptyIcon: "images"
        source: root.together ? Store.still : !root.item ? "" : root.item.kind === "video" ? root.item.thumb : root.item.url
        shade: 0
        AppText { visible: !root.item; anchors { horizontalCenter: parent.horizontalCenter; verticalCenter: parent.verticalCenter; verticalCenterOffset: 44 } text: Store.s.no_studio_yet; color: Theme.textSoft }
        Badge { visible: root.together; solid: true; iconName: "user"; tone: Theme.accentHigh; text: Store.s.you_in_studio; anchors { left: parent.left; top: parent.top; margins: 14 } }
    }
    RowLayout {
        visible: !!root.item
        width: pic.width
        anchors { top: pic.bottom; topMargin: 12; horizontalCenter: parent.horizontalCenter }
        spacing: 10
        AppText { text: root.item ? root.item.name : ""; size: Theme.heading; strong: true }
        AppText { text: root.item ? Store.categoryName(root.item.category) : ""; color: Theme.textFaint; Layout.fillWidth: true }
        GIconButton { objectName: "step2_favourite"; iconName: "star"; on: !!root.item && !!root.item.favorite; tip: on ? Store.s.unfavourite : Store.s.favourite; onTriggered: app.toggleFavorite(root.item.id) }
        GButton { objectName: "step2_adjust"; text: Store.s.view_adjust; iconName: "sliders-horizontal"; onTriggered: Ui.editStudio(root.item.id) }
    }
}
