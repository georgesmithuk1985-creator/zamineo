pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import "../theme"
import "../components"

Item {
    id: page
    EmptyState {
        visible: Store.exports.length === 0
        anchors.centerIn: parent
        iconName: "film"
        title: Store.s.exports_empty_title
        text: Store.s.exports_empty_text
        action: Store.s.nav_projects
        actionIcon: "folder-open"
        onTriggered: app.go("projects")
    }
    ListView {
        id: list
        FollowFocus { area: list }
        visible: count > 0
        anchors.fill: parent
        anchors.rightMargin: -18
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        model: Store.exports.length
        bottomMargin: 20
        T.ScrollBar.vertical: GScrollBar {}
        delegate: Item {
            id: row
            required property int index
            readonly property var file: Store.exports[index] || ({})
            readonly property bool here: !!file.exists
            width: ListView.view.width
            height: Math.max(146, body.implicitHeight) + 40
            Item {
                id: inner
                anchors { fill: parent; rightMargin: 18 }        // the bar runs in the page margin
                Picture {
                    id: pic
                    width: 260
                    height: 146
                    anchors { left: parent.left; top: parent.top; topMargin: 20 }
                    source: row.file.thumb || ""
                    emptyIcon: "video-off"
                    opacity: row.here ? 1 : 0.35
                    GIconButton {
                        objectName: "export_" + row.index + "_play"
                        visible: row.here
                        anchors.centerIn: parent
                        solid: true
                        side: 52; glyph: 22
                        iconName: "play"
                        tip: Store.s.play_file
                        background: Rectangle { radius: 26; color: Qt.rgba(0.04, 0.04, 0.05, parent.hovered ? 0.88 : 0.66); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.17); FocusRing { control: parent.parent; around: 26 } }
                        onTriggered: app.openPath(row.file.path)
                    }
                }
                ColumnLayout {
                    id: body
                    anchors { left: pic.right; leftMargin: 26; right: parent.right; top: parent.top; topMargin: 20 }
                    spacing: 6
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 12
                        AppText { text: row.file.project_name || ""; size: Theme.heading; strong: true; Layout.maximumWidth: 420 }
                        Badge {
                            text: !row.here ? Store.s.file_missing : row.file.verified ? Store.s.checked_ok : Store.s.checked_not
                            tone: !row.here ? Theme.bad : row.file.verified ? Theme.good : Theme.warn
                        }
                        Item { Layout.fillWidth: true }
                        GButton { objectName: "export_" + row.index + "_folder"; tall: 38; iconName: "folder-open"; text: Store.s.show_folder; blockedReason: row.here ? "" : Store.s.file_missing_tip; onTriggered: app.revealPath(row.file.path) }
                        GIconButton { objectName: "export_" + row.index + "_check"; iconName: "refresh-cw"; tone: Theme.textSoft; tip: Store.s.verify_again; onTriggered: app.verifyExport(row.file.id) }
                        GIconButton { objectName: "export_" + row.index + "_remove"; iconName: "x"; tone: Theme.textSoft; tip: Store.s.remove_export; onTriggered: Ui.confirm({ title: Store.s.remove_export, text: Store.s.remove_export_text, note: Store.s.remove_export_note, accept: Store.s.remove, danger: true, icon: "x", run: () => app.removeExport(row.file.id) }) }
                    }
                    AppText {
                        Layout.fillWidth: true
                        text: [row.file.resolution, row.file.codec_text, row.file.fps ? Fmt.f(Store.s.fps_value, { n: row.file.fps }) : "", row.file.duration_text, row.file.size_text, /^[1-9]/.test(row.file.matte_resolution || "") ? Fmt.f(Store.s.matte_size, { n: row.file.matte_resolution }) : "", row.file.created_text].filter(x => x).map(x => Fmt.t(x)).join("   ·   ")
                        color: Theme.textSoft
                    }
                    AppText { Layout.fillWidth: true; text: Fmt.ltr(row.file.path || ""); size: Theme.small; color: Theme.textFaint; elide: Text.ElideMiddle }
                    Checks { objectName: "export_" + row.index + "_checks"; visible: row.here; Layout.fillWidth: true; Layout.topMargin: 8; columns: page.width > 1000 ? 3 : 2; checks: row.file.checks || [] }
                }
                Divider { visible: row.index < list.count - 1; width: parent.width; anchors.bottom: parent.bottom }
            }
        }
    }
}
