import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import "../theme"
import "../components"

RowLayout {
    id: root
    spacing: 14
    readonly property bool narrow: width < (pill.visible ? 1330 : 1090)

    GIconButton {
        objectName: "project_close"
        visible: Store.page === "processing" && Store.hasProject
        iconName: "arrow-left"
        directional: true
        tip: Store.s.close_project
        onTriggered: app.closeProject()
    }
    AppText {
        text: Store.page === "processing" && Store.hasProject ? Store.project.name : Store.s["nav_" + Store.page]
        size: Theme.title
        large: true
        strong: true
        Layout.fillWidth: true
        Layout.minimumWidth: 60
        Layout.maximumWidth: Math.min(Math.ceil(implicitWidth), root.narrow ? 220 : 360)
    }
    GIconButton {
        objectName: "project_rename"
        visible: Store.page === "processing" && Store.hasProject
        iconName: "pencil"
        glyph: 16
        side: 32
        tone: Theme.textSoft
        tip: Store.s.rename
        onTriggered: Ui.ask({ title: Store.s.rename_project, label: Store.s.name, value: Store.project.name, accept: Store.s.save, run: text => app.renameProject(Store.project.id, text) })
    }
    Item { Layout.fillWidth: true }

    // work in progress, visible from every page
    T.Button {
        objectName: "job_pill"
        id: pill
        readonly property var job: Store.job
        visible: Store.busy && !(Store.page === "processing" && Store.jobMine && Store.step === (job.kind === "export" ? 5 : 3))
        implicitHeight: 44
        implicitWidth: work.implicitWidth + 24
        hoverEnabled: true
        focusPolicy: Qt.StrongFocus
        Accessible.name: (job.title || "") + " " + (job.project_name || "") + " " + Fmt.percent(job.progress || 0)
        HoverTip { text: Fmt.t(pill.job.project_name || "") + "\n" + Fmt.t(pill.job.title || ""); active: pill.hovered }
        onClicked: {                             // to the project whose job runs, which may not be the open one
            const step = job.kind === "export" ? 5 : 3
            if (Store.jobElsewhere) app.openProject(job.project_id)
            app.go("processing")
            app.goStep(step)
        }
        background: Rectangle {
            radius: 14
            color: pill.hovered ? Theme.fillHover : Theme.fill
            border.width: 1
            border.color: Theme.line
            FocusRing { control: pill; around: 14 }
        }
        contentItem: Item {
            RowLayout {
                id: work
                anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter }
                spacing: 12
                Column {
                    spacing: 5
                    Layout.preferredWidth: root.width < 1000 ? 96 : root.narrow ? 150 : 210
                    RowLayout {
                        width: parent.width
                        AppText { text: Fmt.t(pill.job.stage_text); size: Theme.small; Layout.fillWidth: true }
                        AppText { text: Fmt.percent(pill.job.progress || 0); size: Theme.small; color: Theme.accentHigh; font.weight: Font.Medium }
                    }
                    Bar { width: parent.width; height: 4; value: pill.job.progress || 0; tone: pill.job.paused || pill.job.pausing ? Theme.textFaint : Theme.accent }
                }
                GIconButton {
                    objectName: "job_pill_pause"
                    visible: !!pill.job.can_pause
                    side: 32; glyph: 16
                    iconName: pill.job.paused || pill.job.pausing ? "play" : "pause"
                    tip: pill.job.paused || pill.job.pausing ? Store.s.resume : Store.s.pause
                    onTriggered: pill.job.paused || pill.job.pausing ? app.resumeJob() : app.pauseJob()
                }
                GIconButton {
                    objectName: "job_pill_cancel"
                    side: 32; glyph: 16
                    iconName: "x"
                    tip: Store.s.cancel_job
                    onTriggered: Ui.confirm({ title: Store.s.cancel_job_title, text: Store.s.cancel_job_text, accept: Store.s.cancel_job, danger: true, icon: "square", run: () => app.cancelJob() })
                }
            }
        }
    }

    T.Button {
        objectName: "system_chip"
        id: machine
        implicitHeight: 38
        implicitWidth: facts.implicitWidth + 22
        hoverEnabled: true
        focusPolicy: Qt.StrongFocus
        Accessible.name: Store.s.this_pc
        onClicked: app.go("settings")
        background: Rectangle { radius: Theme.r2; color: machine.hovered ? Theme.fill : "transparent"; FocusRing { control: machine } }
        HoverTip { text: Fmt.t(Store.system.device_note || ""); active: machine.hovered }
        contentItem: Item {
            Row {
                id: facts
                anchors.centerIn: parent
                spacing: 8
                Icon { name: "cpu"; size: 17; tone: Theme.textFaint; anchors.verticalCenter: parent.verticalCenter }
                AppText { visible: !root.narrow; text: Store.system.device || ""; size: Theme.small; color: Theme.textSoft; anchors.verticalCenter: parent.verticalCenter }
                Rectangle { visible: !root.narrow; width: 1; height: 14; color: Theme.lineStrong; anchors.verticalCenter: parent.verticalCenter }
                AppText {
                    text: Fmt.f(Store.s.ram_free, { n: Number(Store.system.ram_free_gb || 0).toFixed(1) })
                    size: Theme.small
                    color: Store.system.ram_free_gb < 2 ? Theme.warn : Theme.textSoft
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }
    }
    GIconButton { objectName: "look_open"; iconName: "palette"; tone: Theme.accentHigh; tip: Store.s.look_tip; onTriggered: Ui.look() }
    Segmented {
        objectName: "mode"
        name: Store.s.mode
        options: [{ key: false, label: Store.s.mode_easy, tip: Store.s.mode_easy_tip }, { key: true, label: Store.s.mode_pro, tip: Store.s.mode_pro_tip }]
        current: Store.pro
        onPicked: key => app.setProMode(key)
    }
    Segmented {
        objectName: "language"
        name: Store.s.language
        options: [{ key: "en", label: "EN", tip: "English" }, { key: "fa", label: "فا", tip: "فارسی" }]
        current: Store.fa ? "fa" : "en"
        onPicked: key => app.setLanguage(key)
    }
}
