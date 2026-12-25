import QtQuick
import QtQuick.Dialogs
import QtQuick.Layouts
import QtQuick.Templates as T
import "../theme"
import "../components"

ColumnLayout {
    id: root
    property int res: 2160
    property string codec: "h265"
    property string fps: "source"
    property string quality: "youtube"
    property real bitrate: 45
    property bool alpha: false
    readonly property bool preset: res === 2160 && codec === "h265" && fps === "source" && quality === "youtube" && !alpha
    readonly property string folder: Ui.exportFolder || Store.settings.export_folder || Store.system.data_root + "\\exports"
    readonly property bool working: Store.jobMine && Store.job.kind === "export"
    spacing: 14

    readonly property var kept: ["res", "codec", "fps", "quality", "bitrate", "alpha"]
    Component.onCompleted: { const k = Ui.exportChoice; if (k) for (const name of kept) root[name] = k[name]; if (!Store.pro && codec === "prores4444") { codec = "h265"; alpha = false } }
    Component.onDestruction: { const k = ({}); for (const name of kept) k[name] = root[name]; Ui.exportChoice = k }

    function youtube() { res = 2160; codec = "h265"; fps = "source"; quality = "youtube"; alpha = false }
    function start() {
        app.startExport(JSON.stringify({ height: res, fps: fps, codec: codec, quality: quality, bitrate_mbps: bitrate, folder: Ui.exportFolder || Store.settings.export_folder || "", alpha: alpha && codec === "prores4444" }))
    }

    PanelTitle { title: root.working ? Store.s.export_working : Store.s.export_title; text: root.working ? Store.s.ai_working_text : "" }

    PageScroll {
        visible: !root.working
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.leftMargin: -8
        Layout.rightMargin: -15
        gutter: 7
        bottomSpace: 4
        ColumnLayout {
            x: 8
            width: parent.width - 16
            spacing: 16

            T.Button {
                objectName: "export_youtube"
                id: tube
                Layout.fillWidth: true
                implicitHeight: Math.max(92, words.implicitHeight + 34)
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                Accessible.name: Store.s.youtube_4k
                Accessible.checked: root.preset
                Keys.onReturnPressed: click()
                onClicked: root.youtube()
                background: Rectangle {
                    radius: 18
                    color: root.preset ? Theme.accentFill : tube.hovered ? Theme.fillHover : Theme.fill
                    border.width: root.preset ? 2 : 1
                    border.color: root.preset ? Theme.accent : Theme.line
                    FocusRing { control: tube; around: 18 }
                }
                contentItem: Item {
                    Rectangle {
                        id: play
                        width: 52; height: 38; radius: 11
                        color: root.preset ? Theme.accent : Theme.track
                        anchors { left: parent.left; leftMargin: 18; verticalCenter: parent.verticalCenter }
                        Icon { anchors.centerIn: parent; name: "play"; size: 19; stroke: "2.25"; tone: root.preset ? Theme.accentInk : Theme.text }
                    }
                    Column {
                        id: words
                        anchors { left: play.right; leftMargin: 16; right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                        spacing: 4
                        AppText { width: parent.width; text: Store.s.youtube_4k; size: 17; strong: true }
                        AppText { width: parent.width; text: Store.s.youtube_4k_text; size: Theme.small; color: Theme.textSoft; wrapMode: Text.Wrap; maximumLineCount: 2 }
                    }
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 8
                AppText { text: Store.s.resolution; color: Theme.textSoft }
                Segmented { objectName: "export_resolution"; Layout.fillWidth: true; stretch: true; latin: true; name: Store.s.resolution; options: [{ key: 2160, label: "4K" }, { key: 1440, label: "1440p" }, { key: 1080, label: "1080p" }]; current: root.res; onPicked: key => root.res = key }
                Note { text: Store.info.height && Math.min(Store.info.height, Store.info.width) < root.res ? Fmt.f(Store.s.upscale_note, { h: Math.min(Store.info.height, Store.info.width) + "p" }) : "" }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 8
                AppText { text: Store.s.codec; color: Theme.textSoft }
                Segmented {
                    objectName: "export_codec"
                    Layout.fillWidth: true; stretch: true; latin: true; name: Store.s.codec
                    options: [{ key: "h265", label: "H.265", tip: Store.s.h265_tip }, { key: "h264", label: "H.264", tip: Store.s.h264_tip }].concat(Store.pro ? [{ key: "prores4444", label: "ProRes", tip: Store.s.prores_tip }] : [])
                    current: root.codec
                    onPicked: key => { root.codec = key; if (key !== "prores4444") root.alpha = false }
                }
            }
            ColumnLayout {
                visible: Store.pro
                Layout.fillWidth: true
                spacing: 12
                RowLayout {
                    Layout.fillWidth: true
                    AppText { text: Store.s.frame_rate; color: Theme.textSoft; Layout.fillWidth: true }
                    GCombo { objectName: "export_fps"; implicitWidth: 176; name: Store.s.frame_rate; options: [{ key: "source", label: Store.s.fps_source }].concat(["24", "25", "30", "60"].map(f => ({ key: f, label: Fmt.n(f) }))); current: root.fps; onPicked: key => root.fps = key }
                }
                RowLayout {
                    Layout.fillWidth: true
                    AppText { text: Store.s.quality; color: Theme.textSoft; Layout.fillWidth: true }
                    GCombo { objectName: "export_quality"; implicitWidth: 176; name: Store.s.quality; options: [{ key: "youtube", label: Store.s.q_youtube }, { key: "max", label: Store.s.q_max }, { key: "small", label: Store.s.q_small }, { key: "custom", label: Store.s.q_custom }]; current: root.quality; onPicked: key => root.quality = key }
                }
                RowLayout {
                    visible: root.quality === "custom"
                    Layout.fillWidth: true
                    AppText { text: Store.s.bitrate; color: Theme.textSoft; Layout.fillWidth: true }
                    GTextField { objectName: "export_bitrate"; implicitWidth: 176; latin: true; suffix: "Mbps"; text: root.bitrate; validator: IntValidator { bottom: 4; top: 400 } onEditingFinished: root.bitrate = Number(text) }
                }
                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 1
                        AppText { text: Store.s.alpha; color: Theme.textSoft }
                        AppText { Layout.fillWidth: true; text: Store.s.alpha_text; size: Theme.small; color: Theme.textFaint; wrapMode: Text.Wrap; elide: Text.ElideNone }
                    }
                    GSwitch { objectName: "export_alpha"; name: Store.s.alpha; checked: root.alpha; onFlipped: on => { root.alpha = on; if (on) root.codec = "prores4444" } }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 8
                AppText { text: Store.s.save_to; color: Theme.textSoft }
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 46
                    radius: Theme.r2
                    color: Theme.sink(0.26)
                    border.width: 1
                    border.color: Theme.line
                    RowLayout {
                        anchors { fill: parent; leftMargin: 13; rightMargin: 5 }
                        spacing: 9
                        Icon { name: "folder"; size: 18; tone: Theme.textFaint }
                        AppText { text: Fmt.ltr(root.folder); elide: Text.ElideMiddle; Layout.fillWidth: true; HoverHandler { id: over } HoverTip { text: Fmt.ltr(root.folder); active: over.hovered } }
                        GButton { objectName: "export_folder_change"; kind: "quiet"; tall: 36; text: Store.s.change; onTriggered: folders.open() }
                    }
                }
            }
        }
    }
    QueueList { prefix: "step5_queue"; visible: Store.queue.length > (root.working ? 1 : 0); Layout.fillWidth: true }
    Item { visible: root.working; Layout.fillHeight: true }
    Note { visible: !Store.project.full_alpha && !root.working; iconName: "info"; tone: Theme.warn; text: Store.s.needs_full }
    GButton { objectName: "export_go_full"; visible: !Store.project.full_alpha && !root.working; Layout.fillWidth: true; tall: 42; iconName: "wand-sparkles"; text: Store.s.go_full; onTriggered: app.goStep(3) }
    AppText { visible: text !== "" && !root.working; Layout.fillWidth: true; text: Fmt.t(Store.estimate.export_text); size: Theme.small; color: Theme.textFaint; horizontalAlignment: Text.AlignHCenter }
    GButton {
        objectName: "export_start"
        visible: !root.working
        Layout.fillWidth: true
        kind: "primary"
        tall: 52
        iconName: Store.busy ? "plus" : "download"
        text: Store.busy ? Store.s.add_to_queue : Store.s.save_video
        blockedReason: Store.project.full_alpha ? "" : Store.s.needs_full
        onTriggered: root.start()
    }
    FolderDialog { id: folders; title: Store.s.save_to; currentFolder: Fmt.folderUrl(root.folder); onAccepted: { Ui.exportFolder = Fmt.localPath(selectedFolder); app.setSetting("export_folder", Ui.exportFolder) } }
}
