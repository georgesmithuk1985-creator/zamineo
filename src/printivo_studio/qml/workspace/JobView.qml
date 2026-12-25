import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// The main area while the worker runs. Every number comes from the worker.
Item {
    id: root
    readonly property var job: Store.job
    readonly property bool halted: !!job.paused || !!job.pausing                          // the click is shown at once, the engine follows after its picture
    Picture { anchors.fill: parent; radius: 20; source: Store.project.thumb || ""; opacity: 0.20; shade: 0.7 }
    Rectangle { anchors.fill: parent; radius: 20; color: Theme.alpha(Theme.ink, 0.5); border.width: 1; border.color: Theme.line }
    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(620, parent.width - 60)
        spacing: 0
        Ring {
            id: ring
            Layout.alignment: Qt.AlignHCenter
            implicitWidth: Math.min(208, root.height * 0.36)
            value: root.job.progress || 0
            resting: root.halted
            thick: 9
            Column {
                anchors.centerIn: parent
                AppText { anchors.horizontalCenter: parent.horizontalCenter; text: Fmt.percent(root.job.progress || 0); size: 42; large: true; strong: true }
                AppText { visible: !!root.job.paused; anchors.horizontalCenter: parent.horizontalCenter; text: Store.s.paused; color: Theme.textSoft }
            }
        }
        AppText { Layout.fillWidth: true; Layout.topMargin: 26; text: root.job.pausing ? Store.s.pausing : Fmt.t(root.job.stage_text); size: 21; large: true; strong: true; horizontalAlignment: Text.AlignHCenter }
        AppText { Layout.fillWidth: true; Layout.topMargin: 6; visible: text !== ""; text: Fmt.t(root.job.detail); color: Theme.textSoft; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; maximumLineCount: 2 }
        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 28
            spacing: 0
            component Fact: Column {
                property string label: ""
                property string value: ""
                spacing: 4
                Layout.preferredWidth: Math.max(132, Math.min(root.width * 0.42, big.implicitWidth + 40))
                AppText { id: big; width: parent.width; text: parent.value; size: Theme.heading; strong: true; horizontalAlignment: Text.AlignHCenter }
                AppText { width: parent.width; text: parent.label; size: Theme.small; color: Theme.textFaint; horizontalAlignment: Text.AlignHCenter }
            }
            Fact { label: Store.s.frames_done; value: root.job.total ? Fmt.ltr(Fmt.n(root.job.done) + " / " + Fmt.n(root.job.total)) : Store.s.unknown }
            Rectangle { implicitWidth: 1; implicitHeight: 34; color: Theme.line }
            Fact { label: Store.s.frames_per_second; value: root.job.fps > 0 ? Fmt.n(root.job.fps, 1) : Store.s.unknown }
            Rectangle { implicitWidth: 1; implicitHeight: 34; color: Theme.line }
            Fact { label: Store.s.time_left; value: Fmt.t(root.job.eta_text) || Store.s.unknown }
        }
        Note { objectName: "job_crowded"; Layout.topMargin: 22; Layout.alignment: Qt.AlignHCenter; Layout.maximumWidth: 520; iconName: "activity"; tone: Theme.warn; text: Store.system.others_busy >= 40 ? Fmt.f(Store.s.others_busy, { n: Store.system.others_busy }) : "" }
        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 30
            spacing: 10
            GButton { objectName: "job_pause"; visible: !!root.job.can_pause; tall: 44; iconName: root.halted ? "play" : "pause"; text: root.halted ? Store.s.resume : Store.s.pause; onTriggered: root.halted ? app.resumeJob() : app.pauseJob() }
            GButton { objectName: "job_cancel"; kind: "quiet"; tall: 44; iconName: "x"; text: Store.s.cancel_job; onTriggered: Ui.confirm({ title: Store.s.cancel_job_title, text: Store.s.cancel_job_text, accept: Store.s.cancel_job, danger: true, icon: "square", run: () => app.cancelJob() }) }
        }
    }
}
