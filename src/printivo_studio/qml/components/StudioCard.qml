import QtQuick
import QtQuick.Templates as T
import "../theme"

// Studio thumbnail. compact: the small tile of the picker, only picture and name.
T.Button {
    id: root
    property var item: ({})
    property bool compact: false
    property bool chosen: false
    readonly property real picture: Math.round(width * 9 / 16)
    implicitHeight: picture + (compact ? 30 : 56)
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: item.name || ""
    Keys.onReturnPressed: click()

    function rename() { Ui.ask({ title: Store.s.rename_studio, label: Store.s.name, value: item.name, accept: Store.s.save, run: text => app.renameBackground(item.id, text) }) }
    function remove() { if (Store.settings.confirm_delete === false) return app.removeBackground(item.id); Ui.confirm({ title: Store.s.remove_studio, text: Fmt.f(Store.s.remove_studio_text, { name: item.name }), note: Store.s.remove_studio_note, accept: Store.s.remove, danger: true, icon: "trash-2", run: () => app.removeBackground(item.id) }) }

    Picture {
        id: pic
        width: root.width
        height: root.picture
        source: root.item.thumb || ""
        radius: root.compact ? Theme.r2 : Theme.r3
        zoom: root.hovered ? 1.035 : 1
        Behavior on zoom { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
        Rectangle {
            anchors.fill: parent
            anchors.margins: root.chosen ? -3 : 0
            radius: pic.radius + (root.chosen ? 3 : 0)
            color: "transparent"
            border.width: root.chosen ? 2 : 1
            border.color: root.chosen ? Theme.accent : root.hovered ? Theme.lineStrong : Theme.line
        }
        FocusRing { control: root; around: pic.radius }
        Rectangle {
            visible: root.chosen
            width: 24; height: 24; radius: 12
            color: Theme.accent
            anchors { right: parent.right; top: parent.top; margins: 8 }
            Icon { anchors.centerIn: parent; name: "check"; size: 15; stroke: "3"; tone: Theme.accentInk }
        }
        Icon { visible: root.item.kind === "video"; name: "film"; size: 17; tone: Theme.onPicture; anchors { left: parent.left; bottom: parent.bottom; margins: 10 } }
        Loader {
            active: !root.compact
            anchors { right: parent.right; top: parent.top; margins: 9 }
            sourceComponent: GIconButton {
                objectName: root.objectName + "_favourite"
                visible: root.item.favorite || root.hovered || visualFocus
                solid: true
                side: 34; glyph: 17
                iconName: "star"
                on: !!root.item.favorite
                tip: root.item.favorite ? Store.s.unfavourite : Store.s.favourite
                onTriggered: app.toggleFavorite(root.item.id)
            }
        }
    }
    AppText { text: root.item.name || ""; size: root.compact ? Theme.small : Theme.strong; strong: !root.compact; color: root.compact && !root.chosen ? Theme.textSoft : Theme.text; anchors { left: parent.left; leftMargin: 3; right: root.compact ? parent.right : more.left; top: pic.bottom; topMargin: root.compact ? 7 : 10 } }
    AppText { visible: !root.compact; text: Store.categoryName(root.item.category); size: Theme.small; color: Theme.textFaint; anchors { left: parent.left; leftMargin: 3; right: more.left; top: pic.bottom; topMargin: 33 } }
    Loader {
        id: more
        property var menu: null
        active: !root.compact
        anchors { right: parent.right; top: pic.bottom; topMargin: 11 }
        sourceComponent: GIconButton {
            objectName: root.objectName + "_more"
            side: 34; glyph: 18
            iconName: "ellipsis-vertical"
            tone: Theme.textSoft
            tip: Store.s.more
            onTriggered: { more.menu = more.menu || choices.createObject(more); more.menu.popup(more, 0, more.height + 4) }
        }
    }
    Component {                                              // made when it is opened for the first time: a library has many cards
        id: choices
        GMenu {
            GMenuItem { objectName: "studio_menu_adjust"; text: Store.s.view_adjust; iconName: "sliders-horizontal"; onTriggered: Ui.editStudio(root.item.id) }
            GMenuItem { objectName: "studio_menu_favourite"; text: root.item.favorite ? Store.s.unfavourite : Store.s.favourite; iconName: "star"; on: !!root.item.favorite; onTriggered: app.toggleFavorite(root.item.id) }
            GMenuItem { objectName: "studio_menu_rename"; text: Store.s.rename; iconName: "pencil"; onTriggered: root.rename() }
            GMenuItem { objectName: "studio_menu_remove"; text: Store.s.remove; iconName: "trash-2"; danger: true; blockedReason: root.item.builtin ? Store.s.blocked_builtin : ""; onTriggered: root.remove() }
        }
    }
}
