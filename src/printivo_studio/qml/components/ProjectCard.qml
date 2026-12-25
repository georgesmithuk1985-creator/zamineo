import QtQuick
import QtQuick.Templates as T
import "../theme"

T.Button {
    id: root
    property var item: ({})
    readonly property real picture: Math.round(width * 9 / 16)
    readonly property var tones: ({ "new": Theme.calm, preparing: Theme.warn, ready: Theme.calm, preview: Theme.accentHigh, processed: Theme.good, exported: Theme.good, failed: Theme.bad })
    readonly property var work: Store.queue.find(j => j.project_id === item.id) || null              // what runs or waits for this project
    readonly property bool runs: !!work && work.status !== "queued"
    readonly property string state_text: !work ? item.status_text || "" : runs ? work.kind_text + "  ·  " + (Store.job.paused ? work.status_text + "  ·  " : "") + Fmt.percent(Store.job.progress || 0) : work.status_text + "  ·  " + work.kind_text
    implicitHeight: picture + 62
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: (item.name || "") + ", " + state_text
    Keys.onReturnPressed: click()
    onClicked: app.openProject(item.id)

    function rename() { Ui.ask({ title: Store.s.rename_project, label: Store.s.name, value: item.name, accept: Store.s.save, run: text => app.renameProject(item.id, text) }) }
    function remove() { if (Store.settings.confirm_delete === false) return app.deleteProject(item.id); Ui.confirm({ title: Store.s.delete_project, text: Fmt.f(Store.s.delete_project_text, { name: item.name }), note: Store.s.delete_project_note, accept: Store.s.delete_, danger: true, icon: "trash-2", run: () => app.deleteProject(item.id) }) }

    Picture {
        id: pic
        width: root.width
        height: root.picture
        source: root.item.thumb || ""
        emptyIcon: "video-off"
        radius: Theme.r3
        shade: 0.62
        zoom: root.hovered ? 1.035 : 1
        Behavior on zoom { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
        Rectangle { anchors.fill: parent; radius: Theme.r3; color: "transparent"; border.width: 1; border.color: root.hovered ? Theme.lineStrong : Theme.line }
        FocusRing { control: root; around: Theme.r3 }
        Bar { objectName: root.objectName + "_bar"; visible: root.runs; height: 4; value: Store.job.progress || 0; anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 11; rightMargin: 11; bottomMargin: 5 } }
        Badge { objectName: root.objectName + "_state"; solid: true; text: Fmt.t(root.state_text); tone: root.work ? Theme.warn : root.tones[root.item.status] || Theme.calm; anchors { left: parent.left; bottom: parent.bottom; margins: 11 } }
        AppText { text: Fmt.t(root.item.duration_text); size: Theme.small; color: root.item.thumb ? Theme.onPicture : Theme.textSoft; anchors { right: parent.right; bottom: parent.bottom; margins: 14 } }
    }
    AppText { text: root.item.name || ""; size: Theme.strong; strong: true; anchors { left: parent.left; leftMargin: 3; right: more.left; rightMargin: 6; top: pic.bottom; topMargin: 11 } }
    AppText { text: Fmt.t(root.item.created_text) + (root.item.resolution ? "  ·  " + Fmt.t(root.item.resolution) : ""); size: Theme.small; color: Theme.textFaint; anchors { left: parent.left; leftMargin: 3; right: more.left; top: pic.bottom; topMargin: 35 } }
    GIconButton {
        objectName: root.objectName + "_more"
        id: more
        side: 34; glyph: 18
        iconName: "ellipsis-vertical"
        tone: Theme.textSoft
        tip: Store.s.more
        anchors { right: parent.right; top: pic.bottom; topMargin: 12 }
        onTriggered: menu.popup(more, 0, more.height + 4)
        GMenu {
            id: menu
            GMenuItem { objectName: "project_menu_open"; text: Store.s.open; iconName: "folder-open"; onTriggered: app.openProject(root.item.id) }
            GMenuItem { objectName: "project_menu_rename"; text: Store.s.rename; iconName: "pencil"; onTriggered: root.rename() }
            GMenuItem { objectName: "project_menu_delete"; text: Store.s.delete_; iconName: "trash-2"; danger: true; onTriggered: root.remove() }
        }
    }
}
