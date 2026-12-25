pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import "../theme"
import "../components"

Item {
    id: page
    EmptyState {
        visible: Store.projects.length === 0
        anchors.centerIn: parent
        iconName: "folder-open"
        title: Store.s.projects_empty_title
        text: Store.s.projects_empty_text
        action: Store.s.pick_video
        actionIcon: "plus"
        onTriggered: Ui.pickVideo()
    }
    ColumnLayout {
        visible: Store.projects.length > 0
        anchors.fill: parent
        spacing: 18
        RowLayout {
            Layout.fillWidth: true
            AppText { text: Fmt.f(Store.s.projects_count, { n: Store.projects.length }); color: Theme.textSoft; Layout.fillWidth: true }
            GButton { objectName: "projects_new"; kind: "primary"; tall: 42; text: Store.s.new_project; iconName: "plus"; onTriggered: Ui.pickVideo() }
        }
        GridView {
            id: grid
            FollowFocus { area: grid }
            readonly property int columns: Math.max(2, Math.floor((width + 22) / 322))
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            cellWidth: Math.floor((width + 22) / columns)
            cellHeight: Math.round((cellWidth - 22) * 9 / 16) + 62 + 24
            Layout.rightMargin: -22
            boundsBehavior: Flickable.StopAtBounds
            model: Store.projects.length
            topMargin: 4
            bottomMargin: 24
            T.ScrollBar.vertical: GScrollBar {}
            delegate: Item {
                id: slot
                required property int index
                width: grid.cellWidth
                height: grid.cellHeight
                ProjectCard { objectName: "project_" + slot.index; width: slot.width - 22; anchors.left: parent.left; item: Store.projects[slot.index] || ({}) }
            }
        }
    }
}
