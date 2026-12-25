pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import "../theme"

// Everything that runs or waits, in the order in which it is done. Waiting jobs can change places.
ColumnLayout {
    id: root
    property string prefix: "queue"
    readonly property int running: Store.queue.filter(j => j.status !== "queued").length
    visible: Store.queue.length > 0
    spacing: 6

    function stop() { Ui.confirm({ title: Store.s.cancel_job_title, text: Store.s.cancel_job_text, accept: Store.s.cancel_job, danger: true, icon: "square", run: () => app.cancelJob() }) }

    RowLayout {
        Layout.fillWidth: true
        AppText { text: Store.s.queue; strong: true; Layout.fillWidth: true }
        AppText { text: Fmt.n(Store.queue.length); size: Theme.small; color: Theme.textFaint }
    }
    ListView {
        id: list
        objectName: root.prefix
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(contentHeight, 250)
        clip: true
        spacing: 4
        boundsBehavior: Flickable.StopAtBounds
        T.ScrollBar.vertical: GScrollBar {}
        model: Store.queue.length
        delegate: RowLayout {
            id: line
            required property int index
            readonly property var job: Store.queue[index] || ({})
            readonly property bool waits: job.status === "queued"
            objectName: root.prefix + "_" + index
            width: ListView.view.width - (list.contentHeight > list.height ? 12 : 0)
            height: 46
            spacing: 2
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 1
                AppText { Layout.fillWidth: true; text: line.job.project_name || ""; font.weight: line.job.project_id === Store.project.id ? Font.Medium : Font.Normal }
                AppText {
                    Layout.fillWidth: true
                    text: Fmt.t(line.job.kind_text) + "  ·  " + Fmt.t(line.job.status_text) + (line.waits ? "" : "  ·  " + Fmt.percent(Store.job.progress || 0))
                    size: Theme.small
                    color: line.waits ? Theme.textFaint : Theme.accentHigh
                }
            }
            GIconButton { objectName: root.prefix + "_up_" + line.index; visible: line.waits && Store.queue.length - root.running > 1; side: 30; glyph: 16; iconName: "chevron-up"; tone: Theme.textSoft; tip: Store.s.queue_earlier; blockedReason: line.index <= root.running ? Store.s.queue_first : ""; onTriggered: app.moveInQueue(line.job.id, -1) }
            GIconButton { objectName: root.prefix + "_down_" + line.index; visible: line.waits && Store.queue.length - root.running > 1; side: 30; glyph: 16; iconName: "chevron-down"; tone: Theme.textSoft; tip: Store.s.queue_later; blockedReason: line.index >= Store.queue.length - 1 ? Store.s.queue_last : ""; onTriggered: app.moveInQueue(line.job.id, 1) }
            GIconButton { objectName: root.prefix + "_remove_" + line.index; side: 30; glyph: 16; iconName: "x"; tone: Theme.textSoft; tip: line.waits ? Store.s.remove_from_queue : Store.s.cancel_job; onTriggered: line.waits ? app.removeFromQueue(line.job.id) : root.stop() }
        }
    }
}
