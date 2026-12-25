import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// Step 5: the picture that will be saved, or the finished file with its measured checks.
Item {
    id: root
    readonly property var file: Store.saved
    readonly property bool outdated: !!file && !!file.recipe && file.recipe !== Store.project.recipe      // the look, the studio or a correction changed after saving
    // the picture that will be saved: the live one while the look is newer than the comparison video, else one out of that video
    readonly property string next: Store.project.pack_stale && Store.still !== "" ? Store.still : Store.project.poster || Store.still
    readonly property real w: Math.min(width, (height - (file ? details.implicitHeight + 22 : 60)) * 16 / 9)

    Picture {
        id: pic
        width: root.w
        height: root.w * 9 / 16
        anchors.horizontalCenter: parent.horizontalCenter
        y: Math.max(0, (root.height - height - (root.file ? details.implicitHeight + 22 : 46)) / 2)
        radius: 16
        source: root.file && !root.outdated ? root.file.thumb || "" : root.next
        shade: 0
        GIconButton {
            objectName: "export_play"
            visible: !!root.file && root.file.exists && !root.outdated
            anchors.centerIn: parent
            solid: true
            side: 76; glyph: 32
            iconName: "play"
            tip: Store.s.play_file
            background: Rectangle { radius: 38; color: Qt.rgba(0.04, 0.04, 0.05, parent.hovered ? 0.86 : 0.66); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.17); FocusRing { control: parent.parent; around: 38 } }
            onTriggered: app.openPath(root.file.path)
        }
    }
    AppText { visible: !root.file; anchors { top: pic.bottom; topMargin: 16; horizontalCenter: parent.horizontalCenter } text: Store.s.export_hint; color: Theme.textFaint; horizontalAlignment: Text.AlignHCenter }
    ColumnLayout {
        id: details
        visible: !!root.file
        width: Math.max(560, pic.width)
        anchors { top: pic.bottom; topMargin: 18; horizontalCenter: parent.horizontalCenter }
        spacing: 14
        Note { objectName: "export_outdated"; Layout.fillWidth: true; iconName: "triangle-alert"; tone: Theme.warn; text: root.outdated ? Store.s.export_outdated : "" }
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            Icon { name: !root.file || !root.file.exists ? "circle-x" : root.file.verified ? "badge-check" : "circle-alert"; size: 26; tone: !root.file || !root.file.exists ? Theme.bad : root.file.verified ? Theme.good : Theme.warn }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                AppText { Layout.fillWidth: true; text: !root.file ? "" : !root.file.exists ? Store.s.file_missing : root.file.verified ? Store.s.export_ready : Store.s.export_unchecked; size: Theme.heading; strong: true }
                AppText { Layout.fillWidth: true; text: root.file ? Fmt.ltr(root.file.file_name) : ""; color: Theme.textFaint; elide: Text.ElideMiddle }
            }
            GButton { objectName: "export_open"; visible: root.outdated && root.file.exists; tall: 42; iconName: "play"; text: Store.s.play_file; onTriggered: app.openPath(root.file.path) }
            GButton { objectName: "export_folder"; tall: 42; iconName: "folder-open"; text: Store.s.show_folder; onTriggered: app.revealPath(root.file.path) }
            GIconButton { objectName: "export_check"; side: 42; iconName: "refresh-cw"; tone: Theme.textSoft; tip: Store.s.verify_again; onTriggered: app.verifyExport(root.file.id) }
        }
        Checks { objectName: "export_checks"; Layout.fillWidth: true; columns: 3; checks: root.file ? root.file.checks || [] : [] }
    }
}
