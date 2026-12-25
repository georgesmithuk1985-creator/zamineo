pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"
import "../workspace"

// The project workspace: five steps on top, a large picture, one panel with one main action.
Item {
    id: page
    readonly property int step: Store.hasProject ? Store.step : 1
    readonly property bool jobHere: Store.jobMine && ((step === 3 && Store.job.kind !== "export") || (step === 5 && Store.job.kind === "export"))
    readonly property bool playerHere: Store.hasProject && (step === 1 || step === 3 || step === 4) && !jobHere
    property bool adjusting: false          // Pro: the panel shows the inspector
    property bool fixing: false
    property string view: "slider"
    readonly property var allViews: [
        { key: "side", label: Store.s.view_side, icon: "columns-2" },
        { key: "slider", label: Store.s.view_slider, icon: "square-split-horizontal" },
        { key: "after", label: Store.s.view_after, icon: "sparkles" },
        { key: "before", label: Store.s.view_before, icon: "video" },
        { key: "matte", label: Store.s.view_matte, icon: "contrast" }].concat(Store.pro ? [{ key: "still", label: Store.s.view_still, icon: "sliders-horizontal" }] : [])

    readonly property bool packed: step === 4 && !!Store.project.pack_url
    // without a comparison video there is only the original and, in Pro mode, the live picture
    readonly property string shown: step !== 4 ? "before" : packed ? view : pro ? "still" : "before"
    property int asked: -1                  // frame of the newest live request
    property int arrived: -1                // frame that app.stillUrl shows; -1 with asked === -1: closed or failed, nothing is being made

    function askStill() { asked = core.frame; app.setStillFrame(core.frame) }
    function goLive() {
        if (step !== 4 || !pro || shown === "still") return
        core.pause()
        askStill()
        view = "still"
    }
    function startLive() {                  // the first picture is often empty, so begin a little later
        if (step !== 4 || packed || !core.ready) return
        if (core.position < 50) core.seekMs(core.duration * 0.1)
        else askStill()
    }
    Connections { target: Ui; function onLookTouched() { page.goLive() } }
    Connections { target: Store; function onStillChanged() { if (!Store.still) page.asked = -1; page.arrived = page.asked } }

    onStepChanged: { fixing = false; core.pause(); viewer.fit(); if (step === 1 || step === 5) adjusting = false; startLive() }
    onFixingChanged: if (fixing) { core.pause(); adjusting = false }
    onJobHereChanged: core.pause()
    readonly property bool pro: Store.pro
    onProChanged: { if (!pro) { adjusting = false; if (view === "still") view = "slider" } }
    readonly property int openDialogs: Ui.dialogs
    onOpenDialogsChanged: if (openDialogs > 0) core.pause()

    readonly property alias player: core
    PlayerCore {
        id: core
        source: !Store.hasProject ? "" : page.packed ? Store.project.pack_url : page.step === 1 || page.step === 3 || page.step === 4 ? Store.project.proxy_url || "" : ""
        tiles: page.packed ? 3 : 1
        fps: Store.fps
        shape: page.packed || !(Store.info.height > 0) ? 0 : Store.info.width / Store.info.height
        startFrame: page.packed ? Store.project.pack_start_frame || 0 : 0
        onBroken: if (!page.packed && Store.hasProject) app.makeProxy()
        onReadyChanged: if (ready) firstLive.restart()
        onFrameChanged: if (!playing && page.step === 4) stillLater.restart()
        onPlayingChanged: if (!playing && page.step === 4) stillLater.restart()
    }
    Timer { id: firstLive; interval: 1; onTriggered: page.startLive() }
    Timer { id: stillLater; interval: 220; onTriggered: if (page.step === 4 && core.ready) page.askStill() }

    ColumnLayout {
        anchors.fill: parent
        anchors.bottomMargin: Theme.margin
        spacing: 16

        Stepper { Layout.fillWidth: true }

        DropStage {
            visible: !Store.hasProject
            Layout.fillWidth: true
            Layout.fillHeight: true
            centred: true
            title: Store.s.import_title
            text: Store.s.hero_text
        }

        RowLayout {
            visible: Store.hasProject
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 22

            Item {
                id: main
                Layout.fillWidth: true
                Layout.fillHeight: true
                Item { id: seat; anchors.fill: parent }
                Viewer {
                    id: viewer
                    parent: Ui.immersive ? Ui.stage : seat
                    anchors.fill: parent
                    visible: page.playerHere
                    focus: true
                    core: page.player
                    view: page.shown
                    views: page.packed ? page.allViews : []
                    liveReady: page.arrived === core.frame || page.asked < 0
                    marks: page.step === 4 ? Store.issues : []
                    range: page.step === 3 && steps.item && steps.item.choice === "preview" ? Math.min(core.duration, (Store.settings.preview_seconds || 10) * 1000) : 0
                    fixing: page.fixing && page.step === 4
                    onViewPicked: key => { if (key === "still") page.goLive(); else page.view = key }
                }
                StudioView { anchors.fill: parent; visible: page.step === 2 }
                JobView { anchors.fill: parent; visible: page.jobHere }
                ExportView { anchors.fill: parent; visible: page.step === 5 && !page.jobHere }
            }

            GlassPanel {
                Layout.preferredWidth: page.width > 1120 ? 364 : 336
                Layout.fillHeight: true
                radius: 24
                ColumnLayout {
                    anchors { fill: parent; margins: 22 }
                    spacing: 16
                    Segmented {
                        objectName: "panel"
                        visible: Store.pro && page.step >= 2 && page.step <= 4 && !page.fixing && !page.jobHere
                        Layout.fillWidth: true
                        stretch: true
                        name: Store.s.panel
                        options: [{ key: false, label: Store.s["step_" + page.step] }, { key: true, label: Store.s.adjust, icon: "sliders-horizontal" }]
                        current: page.adjusting
                        onPicked: key => page.adjusting = key
                    }
                    Loader {
                        id: steps
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        active: Store.hasProject
                        sourceComponent: page.adjusting && !page.jobHere ? inspector : [stepImport, stepStudio, stepAI, stepCheck, stepExport][page.step - 1]
                        onLoaded: settle.restart()
                        NumberAnimation { id: settle; target: steps; property: "opacity"; from: 0; to: 1; duration: Theme.smooth }
                    }
                }
            }
        }
    }
    Component { id: stepImport; StepImport {} }
    Component { id: stepStudio; StepStudio {} }
    Component { id: stepAI; StepAI { core: page.player } }
    Component { id: stepCheck; StepCheck { core: page.player; brush: viewer.brush; fixing: page.fixing; onFix: on => page.fixing = on } }
    Component { id: stepExport; StepExport {} }
    Component { id: inspector; Inspector {} }
}
