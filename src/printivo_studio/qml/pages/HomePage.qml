pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

Item {
    id: page
    readonly property int columns: width > 1180 ? 4 : 3
    readonly property int recent: Math.min(columns, Store.projects.length)
    readonly property real card: (width - (columns - 1) * 20) / columns

    PageScroll {
        anchors.fill: parent
        anchors.rightMargin: -18
        gutter: 18
        bottomSpace: 20
        Column {
            width: parent.width
            spacing: 0

            DropStage {
                width: parent.width
                height: Math.max(276, Math.min(400, page.height - (page.card * 9 / 16) - 62 - 210))
            }

            // the way, quietly
            Item {
                width: parent.width
                height: 116
                Repeater {
                    model: 5
                    Item {
                        id: stop
                        required property int index
                        width: parent.width / 5
                        height: 60
                        y: 30
                        x: (Store.rtl ? 4 - index : index) * width
                        Rectangle {
                            visible: stop.index < 4
                            height: 1
                            color: Theme.line
                            width: stop.width - 32 - label.shownWidth - 34
                            y: 16
                            x: Store.rtl ? -2 : stop.width - width + 2
                        }
                        Rectangle {
                            id: disc
                            width: 32
                            height: 32
                            radius: 16
                            anchors.left: parent.left
                            color: Theme.fill
                            border.width: 1
                            border.color: Theme.line
                            AppText { anchors.centerIn: parent; text: Fmt.n(stop.index + 1); size: Theme.small; strong: true; color: Theme.accentHigh; horizontalAlignment: Text.AlignHCenter }
                        }
                        AppText {
                            id: label
                            readonly property real shownWidth: Math.min(implicitWidth, width)
                            text: Store.s["path_" + (stop.index + 1)]
                            font.weight: Font.Medium
                            color: Theme.textSoft
                            anchors { left: disc.right; leftMargin: 11; right: parent.right; rightMargin: 14; verticalCenter: disc.verticalCenter }
                        }
                    }
                }
            }

            RowLayout {
                width: parent.width
                height: 34
                visible: page.recent > 0
                AppText { text: Store.s.recent; size: Theme.heading; strong: true; Layout.fillWidth: true }
                GButton { objectName: "home_all_projects"; kind: "quiet"; tall: 34; text: Store.s.all_projects; iconName: "chevron-right"; iconLast: true; directional: true; onTriggered: app.go("projects") }
            }
            Item { width: 1; height: 12; visible: page.recent > 0 }
            Row {
                spacing: 20
                anchors.left: parent.left
                Repeater {
                    model: page.recent
                    ProjectCard { objectName: "project_" + index; required property int index; width: page.card; item: Store.projects[index] || ({}) }
                }
            }
        }
    }
}
