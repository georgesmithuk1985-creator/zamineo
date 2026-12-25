pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import QtMultimedia
import "../theme"
import "../components"
import "../workspace"

// Camera, microphone and studio in real time: record, broadcast, or hand the picture to Zoom and OBS.
Item {
    id: page
    readonly property var live: app.live
    readonly property var v: live.view
    readonly property var o: live.options
    readonly property bool on: v.on === true
    readonly property string notYet: !on ? Store.s.live_loading : v.camera !== "on" ? v.camera_text : ""      // nothing to record or send
    readonly property bool recording: v.record === "on" || v.record === "opening"
    readonly property bool casting: v.broadcast !== "off" && v.broadcast !== "failed"
    readonly property string locked: v.sending ? Store.s.live_err_locked : v.session === "loading" ? Store.s.live_loading : ""
    property string tab: "studio"
    Component.onCompleted: { live.setSink(screen.videoSink); live.open() }
    Component.onDestruction: live.close()

    function switchOn() {
        if (v.job_running) Ui.confirm({ title: Store.s.live_job_title, text: Store.s.live_job_text, icon: "camcorder", accept: Store.s.live_on, run: () => live.start() })
        else live.start()
    }
    function switchOff() {
        if (v.sending) Ui.confirm({ title: Store.s.live_off_title, text: Store.s.live_off_text, icon: "video-off", accept: Store.s.live_off, danger: true, run: () => live.stop() })
        else live.stop()
    }
    function cast() {
        if (casting) return Ui.confirm({ title: Store.s.live_end_title, text: Store.s.live_end_text, icon: "cast", accept: Store.s.live_end, danger: true, run: () => live.broadcast(false) })
        const place = o.platform === "youtube" ? "YouTube" : o.address
        Ui.confirm({ title: Store.s.live_go_title, text: Fmt.f(Store.s.live_go_text, { place: place }), note: o.platform === "youtube" ? Store.s.live_go_note : "", icon: "cast", accept: Store.s.live_go, run: () => live.broadcast(true) })
    }

    component Labelled: ColumnLayout {
        id: box
        property string label: ""
        property string note: ""
        default property alias control: hold.data
        Layout.fillWidth: true
        spacing: 7
        AppText { text: box.label; color: Theme.textSoft; Layout.fillWidth: true }
        ColumnLayout { id: hold; Layout.fillWidth: true; spacing: 8 }
        AppText { visible: box.note !== ""; Layout.fillWidth: true; text: box.note; size: Theme.small; color: Theme.textFaint; wrapMode: Text.Wrap; elide: Text.ElideNone }
    }
    component Toggle: RowLayout {
        id: line
        property string label: ""
        property string note: ""
        property string key: ""
        Layout.fillWidth: true
        spacing: 12
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            AppText { Layout.fillWidth: true; text: line.label; font.weight: Font.Medium; wrapMode: Text.Wrap; elide: Text.ElideNone }
            AppText { visible: line.note !== ""; Layout.fillWidth: true; text: line.note; size: Theme.small; color: Theme.textFaint; wrapMode: Text.Wrap; elide: Text.ElideNone }
        }
        GSwitch { objectName: "live_" + line.key; Layout.alignment: Qt.AlignTop; name: line.label; checked: !!page.o[line.key]; onFlipped: on => page.live.setOption(line.key, on) }
    }
    // a number with its slider; look: part of the picture, else a setting of the sound
    component Tune: ColumnLayout {
        id: tune
        property string key: ""
        property string label: ""
        property string tip: ""
        property string unit: ""
        property real from: 0
        property real to: 1
        property real step: 0.01
        property bool sound: false
        property bool sideways: false          // moves the way the user sees it, also in the mirrored preview
        readonly property bool turned: sideways ? page.o.mirror === true : Store.rtl
        readonly property real shown: sideways && turned ? -dial.value : dial.value
        readonly property real standard: sound ? 0 : Store.lookDefault(key)
        readonly property real given: { const x = sound ? page.o[key] : (page.o.look || {})[key]; return x === undefined ? standard : x }
        function send() { if (sound) page.live.setOption(key, dial.value); else page.live.setLook(key, dial.value) }
        Layout.fillWidth: true
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 24
            AppText { text: tune.label; color: Theme.textSoft; Layout.fillWidth: true; HoverHandler { id: over } HoverTip { text: tune.tip; active: over.hovered } }
            AppText { text: !tune.sound ? (tune.from < 0 ? Fmt.signed(tune.shown) : Fmt.n(dial.value * 100)) : Fmt.ltr((dial.value > 0 ? "+" : dial.value < 0 ? "\u2212" : "") + Fmt.n(Math.abs(dial.value))) + " " + tune.unit; font.weight: Font.Medium; color: Math.abs(dial.value - tune.standard) > 0.004 ? Theme.accentHigh : Theme.textSoft }
        }
        GSlider {
            id: dial
            objectName: "live_" + tune.key
            LayoutMirroring.enabled: tune.turned
            Layout.fillWidth: true
            name: tune.label
            from: tune.from
            to: tune.to
            stepSize: tune.step
            bipolar: tune.from < 0
            value: tune.given
            onMoved: if (!slow.running) { tune.send(); slow.start() } else slow.pending = true
            onPressedChanged: if (!pressed) tune.send()
            TapHandler { onDoubleTapped: { dial.value = tune.standard; tune.send() } }
            Connections { target: page; function onOChanged() { if (!dial.pressed) dial.value = tune.given } }
            Timer { id: slow; property bool pending: false; interval: 80; onTriggered: if (pending) { pending = false; tune.send(); start() } }
        }
    }

    // ---- picture and buttons ----
    Item {
        id: main
        anchors { left: parent.left; right: side.left; rightMargin: 24; top: parent.top; bottom: parent.bottom; bottomMargin: 20 }

        Rectangle {
            id: frame
            readonly property real room: main.height - controls.height - 18 - (hints.visible ? hints.height + 14 : 0)
            width: Math.min(parent.width, room * 16 / 9)
            height: Math.round(width * 9 / 16)
            anchors.horizontalCenter: parent.horizontalCenter
            color: Theme.well
            radius: screen.visible ? 3 : Theme.r3
            border.width: 1
            border.color: page.casting ? Theme.bad : Theme.line
            VideoOutput {
                id: screen
                anchors { fill: parent; margins: 1 }
                visible: page.on && page.v.camera === "on"
                fillMode: VideoOutput.PreserveAspectFit
                transform: Scale { origin.x: screen.width / 2; xScale: page.o.mirror ? -1 : 1 }
            }
            EmptyState {
                visible: !screen.visible && !page.v.active
                anchors.centerIn: parent
                width: Math.min(440, parent.width - 40)
                iconName: "camcorder"
                title: page.v.session === "failed" ? Store.s.live_failed_title : Store.s.live_empty_title
                text: page.v.session === "failed" ? page.v.error : Store.s.live_empty_text
            }
            Column {
                visible: !screen.visible && page.v.active === true
                anchors.centerIn: parent
                width: Math.min(460, parent.width - 40)
                spacing: 14
                Icon { id: waiting; anchors.horizontalCenter: parent.horizontalCenter; name: page.v.camera === "failed" || page.v.camera === "lost" ? "camera-off" : "loader-circle"; size: 34; tone: Theme.textSoft; RotationAnimation on rotation { running: waiting.visible && page.v.camera === ""; from: 0; to: 360; duration: 1100; loops: Animation.Infinite; onRunningChanged: if (!running) parent.rotation = 0 } }
                AppText { width: parent.width; text: page.v.camera_text || ""; color: Theme.textSoft; wrapMode: Text.Wrap; elide: Text.ElideNone; horizontalAlignment: Text.AlignHCenter }
            }
            Row {
                anchors { left: parent.left; top: parent.top; margins: 14 }
                spacing: 8
                Badge { visible: page.recording; solid: true; tone: Theme.bad; text: Store.s.live_rec + "  " + Fmt.clock(page.v.record_time) }
                Badge { visible: page.casting; solid: true; tone: page.v.broadcast === "on" ? Theme.bad : Theme.warn; iconName: "cast"; text: page.v.broadcast === "on" ? Store.s.live_live + "  " + Fmt.clock(page.v.live_time) : page.v.broadcast === "ending" ? Store.s.live_ending : Store.s.live_connecting }
                Badge { visible: page.v.virtual === "used"; solid: true; tone: Theme.good; text: "Zoom / OBS" }
            }
            Column {                                                       // the presenter stands away from the table: big enough to read from there
                visible: page.v.room === "wait" && screen.visible
                anchors.centerIn: parent
                spacing: 6
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 150; height: 150; radius: 75
                    color: "#B0101014"
                    AppText { objectName: "live_room_count"; anchors.centerIn: parent; text: Fmt.n(page.v.room_left || 0, 0); size: 84; color: "white"; font.weight: Font.Bold }
                }
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: step.implicitWidth + 32; height: step.implicitHeight + 16; radius: height / 2
                    color: "#B0101014"
                    AppText { id: step; anchors.centerIn: parent; text: Store.s.live_room_step; size: 20; color: "white" }
                }
            }
            Badge { visible: page.on && page.v.fps > 0; solid: true; anchors { right: parent.right; top: parent.top; margins: 14 } tone: page.v.fps >= 24 ? Theme.good : Theme.warn; text: Fmt.f(Store.s.fps_value, { n: Math.round(page.v.fps) }) }
        }

        ColumnLayout {
            id: hints
            anchors { left: frame.left; right: frame.right; top: controls.bottom; topMargin: 14 }
            visible: !!page.v.hint
            Note { iconName: "triangle-alert"; tone: Theme.warn; text: Fmt.t(page.v.hint || "") }
        }

        RowLayout {
            id: controls
            readonly property bool tight: width < 700
            anchors { left: frame.left; right: frame.right; top: frame.bottom; topMargin: 18 }
            height: 52
            spacing: 10
            GButton { objectName: "live_start"; visible: !page.v.active; kind: "primary"; tall: 52; iconName: "camcorder"; text: Store.s.live_on; blockedReason: !page.o.has_camera ? Store.s.live_no_camera : !page.o.studio ? Store.s.choose_studio : ""; onTriggered: page.switchOn() }
            GButton { objectName: "live_record"; visible: page.v.active === true; kind: page.recording ? "danger" : "primary"; tall: 52; iconName: page.recording ? "circle-stop" : "circle-dot"; text: page.recording ? Store.s.live_record_stop : Store.s.live_record; busy: page.v.record === "ending"; blockedReason: page.recording ? "" : page.notYet; onTriggered: page.live.record(!page.recording) }
            GButton { objectName: "live_broadcast"; visible: page.v.active === true; kind: page.casting ? "danger" : "glass"; tall: 52; iconName: "cast"; text: page.casting ? Store.s.live_end : Store.s.live_broadcast; busy: page.v.broadcast === "ending"; blockedReason: page.casting ? "" : page.notYet || (!page.o.key_hint || (page.o.platform === "custom" && !page.o.address) ? Store.s.live_no_key : ""); onTriggered: page.cast() }
            Item { Layout.fillWidth: true }
            GIconButton { objectName: "live_mute"; visible: page.v.active === true; side: 44; on: page.v.muted === true; iconName: page.v.muted ? "volume-x" : "audio-lines"; tip: page.v.muted ? Store.s.live_unmute : Store.s.live_mute; onTriggered: page.live.setMuted(!page.v.muted) }
            Bar { visible: page.v.active === true; Layout.preferredWidth: controls.tight ? 48 : 120; value: Math.pow(page.live.level, 0.5); tone: page.live.level > 0.9 ? Theme.bad : Theme.good; Accessible.name: Store.s.live_level }
            GButton { objectName: "live_stop"; visible: page.v.active === true; tall: 52; iconName: "video-off"; text: controls.tight ? "" : Store.s.live_off; tip: controls.tight ? Store.s.live_off : ""; onTriggered: page.switchOff() }
        }
    }

    // ---- settings ----
    GlassPanel {
        id: side
        anchors { right: parent.right; top: parent.top; bottom: parent.bottom; bottomMargin: 20 }
        width: 396
        Segmented {
            id: tabs
            objectName: "live_tab"
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 16 }
            stretch: true
            name: Store.s.nav_live
            options: ["studio", "look", "devices", "cast", "files"].map(k => ({ key: k, label: Store.s["live_tab_" + k] }))
            current: page.tab
            onPicked: key => page.tab = key
        }
        Loader {
            anchors { left: parent.left; right: parent.right; top: tabs.bottom; bottom: parent.bottom; leftMargin: 20; rightMargin: 20; topMargin: 18; bottomMargin: 16 }
            sourceComponent: ({ studio: studios, look: appearance, devices: devices, cast: broadcast, files: files })[page.tab]
        }
    }

    Component {
        id: studios
        GridView {
            id: grid
            FollowFocus { area: grid }
            clip: true
            cellWidth: Math.floor(width / 2)
            cellHeight: Math.round((cellWidth - 12) * 9 / 16) + 40
            topMargin: 5
            boundsBehavior: Flickable.StopAtBounds
            model: Store.backgrounds.length
            T.ScrollBar.vertical: GScrollBar {}
            delegate: Item {
                id: slot
                required property int index
                width: grid.cellWidth
                height: grid.cellHeight
                StudioCard {
                    objectName: "live_studio_" + slot.index
                    compact: true
                    width: slot.width - 12
                    anchors.horizontalCenter: parent.horizontalCenter
                    item: Store.backgrounds[slot.index] || ({})
                    chosen: item.id === page.o.studio
                    onClicked: page.live.setOption("studio", item.id)
                }
            }
        }
    }

    Component {
        id: appearance
        PageScroll {
            gutter: 14
            ColumnLayout {
                width: parent.width
                spacing: 12
                Labelled {
                    label: Store.s.live_room
                    note: page.v.room === "ready" ? Store.s.live_room_ready : Store.s.live_room_note
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        GButton { objectName: "live_room"; Layout.fillWidth: true; tall: 42; iconName: "camera"; busy: page.v.room === "wait"; text: page.v.room === "wait" ? Fmt.f(Store.s.live_room_wait, { n: page.v.room_left }) : page.v.room === "ready" ? Store.s.live_room_again : Store.s.live_room_take; blockedReason: page.v.active !== true ? Store.s.live_room_off : page.notYet || (page.v.sending ? Store.s.live_err_locked : ""); onTriggered: page.live.photographRoom(true) }
                        GIconButton { objectName: "live_room_forget"; visible: page.v.room === "ready" || page.v.room === "wait"; side: 42; iconName: "x"; tip: Store.s.live_room_forget; onTriggered: page.live.photographRoom(false) }
                    }
                }
                Divider {}
                Tune { key: "fg_scale"; label: Store.s.live_size; from: 0.5; to: 1.5 }
                Tune { key: "fg_x"; label: Store.s.pos_x; tip: Store.s.fg_x_tip; from: -0.5; to: 0.5; sideways: true }
                Tune { key: "fg_y"; label: Store.s.pos_y; tip: Store.s.fg_y_tip; from: -0.5; to: 0.5 }
                Divider {}
                Tune { key: "bg_blur"; label: Store.s.live_blur; tip: Store.s.bg_blur_tip }
                Tune { key: "bg_scale"; label: Store.s.live_zoom; tip: Store.s.bg_scale_tip; from: 1; to: 2 }
                Divider {}
                Tune { key: "exposure"; label: Store.s.exposure; tip: Store.s.exposure_tip; from: -1 }
                Tune { key: "temperature"; label: Store.s.temperature; tip: Store.s.temperature_tip; from: -1 }
                Tune { key: "color_match"; label: Store.s.color_match; tip: Store.s.color_match_tip }
                Tune { key: "light_wrap"; label: Store.s.light_wrap; tip: Store.s.light_wrap_tip }
                Tune { key: "shadow"; label: Store.s.shadow; tip: Store.s.shadow_tip }
                Tune { key: "edge_shift"; label: Store.s.edge_shift; tip: Store.s.edge_shift_tip; from: -1 }
                GButton { objectName: "live_look_reset"; Layout.fillWidth: true; iconName: "rotate-ccw"; text: Store.s.reset_value; onTriggered: page.live.resetLook() }
                Note { text: Store.s.live_look_note }
            }
        }
    }

    Component {
        id: devices
        PageScroll {
            gutter: 14
            ColumnLayout {
                width: parent.width
                spacing: 20
                Labelled {
                    label: Store.s.live_camera
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        GCombo { objectName: "live_camera"; Layout.fillWidth: true; name: Store.s.live_camera; enabled: !page.locked; opacity: enabled ? 1 : 0.5; options: page.o.cameras || []; current: page.o.camera; onPicked: key => page.live.setOption("camera", key) }
                        GIconButton { objectName: "live_refresh"; side: 42; iconName: "refresh-cw"; tip: Store.s.live_refresh; onTriggered: page.live.refreshDevices() }
                    }
                }
                Labelled {
                    label: Store.s.live_microphone
                    GCombo { objectName: "live_microphone"; Layout.fillWidth: true; name: Store.s.live_microphone; enabled: !page.locked; opacity: enabled ? 1 : 0.5; options: page.o.microphones || []; current: page.o.microphone; onPicked: key => page.live.setOption("microphone", key) }
                    Tune { key: "gain"; sound: true; label: Store.s.live_gain; unit: "dB"; from: -20; to: 20; step: 1 }
                    Tune { key: "delay"; sound: true; label: Store.s.live_delay; tip: Store.s.live_delay_tip; unit: Store.s.live_ms; from: -300; to: 500; step: 10 }
                }
                Labelled {
                    label: Store.s.live_size_out
                    Segmented { objectName: "live_height"; Layout.fillWidth: true; stretch: true; enabled: !page.locked; opacity: enabled ? 1 : 0.5; name: Store.s.live_size_out; options: [{ key: 1080, label: "1080p" }, { key: 720, label: "720p" }]; current: page.o.height; onPicked: key => page.live.setOption("height", key) }
                }
                Labelled {
                    label: Store.s.live_edges
                    note: Store.s.live_edges_note
                    Segmented { objectName: "live_quality"; Layout.fillWidth: true; stretch: true; enabled: !page.locked; opacity: enabled ? 1 : 0.5; name: Store.s.live_edges; options: [{ key: "exact", label: Store.s.live_exact }, { key: "light", label: Store.s.live_light }]; current: page.o.quality; onPicked: key => page.live.setOption("quality", key) }
                }
                Note { visible: page.locked !== ""; iconName: "lock"; text: page.locked }
                Divider {}
                Toggle { key: "mirror"; label: Store.s.live_mirror; note: Store.s.live_mirror_note }
                Toggle { key: "raw"; label: Store.s.live_raw; note: Store.s.live_raw_note }
            }
        }
    }

    Component {
        id: broadcast
        PageScroll {
            gutter: 14
            ColumnLayout {
                width: parent.width
                spacing: 18
                PanelTitle { title: Store.s.live_cast_title }
                Segmented { objectName: "live_platform"; Layout.fillWidth: true; stretch: true; enabled: !page.casting; opacity: enabled ? 1 : 0.5; name: Store.s.live_place; options: [{ key: "youtube", label: "YouTube" }, { key: "custom", label: Store.s.live_custom }]; current: page.o.platform; onPicked: key => page.live.setOption("platform", key) }
                AppText { visible: page.o.platform === "youtube"; Layout.fillWidth: true; text: Fmt.t(Store.s.live_youtube_steps); color: Theme.textSoft; wrapMode: Text.Wrap; elide: Text.ElideNone }
                GButton { objectName: "live_youtube"; visible: page.o.platform === "youtube"; iconName: "external-link"; text: Store.s.live_youtube_open; onTriggered: app.openPath("https://www.youtube.com/live_dashboard") }
                Labelled {
                    visible: page.o.platform === "custom"
                    label: Store.s.live_address
                    GTextField { objectName: "live_address"; latin: true; Layout.fillWidth: true; placeholderText: "rtmp://"; text: page.o.address || ""; onEditingFinished: if (text !== page.o.address) page.live.setOption("address", text) }
                }
                Labelled {
                    label: Store.s.live_key
                    note: Store.s.live_key_note
                    RowLayout {
                        visible: !!page.o.key_hint
                        Layout.fillWidth: true
                        Badge { iconName: "lock"; tone: Theme.good; text: Fmt.ltr(page.o.key_hint || ""); Layout.fillWidth: true }
                        GButton { objectName: "live_key_remove"; kind: "quiet"; tall: 38; text: Store.s.remove; onTriggered: page.live.removeKey() }
                    }
                    RowLayout {
                        visible: !page.o.key_hint
                        Layout.fillWidth: true
                        spacing: 8
                        GTextField { id: secret; objectName: "live_key"; latin: true; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: Store.s.live_key; onAccepted: save.triggered() }
                        GButton { id: save; objectName: "live_key_save"; tall: 42; text: Store.s.save; blockedReason: secret.text.trim() ? "" : Store.s.blocked_empty; onTriggered: { if (!secret.text.trim()) return; page.live.saveKey(secret.text); secret.text = "" } }
                    }
                }
                Labelled {
                    label: Store.s.live_rate
                    note: Store.s.live_rate_note
                    Segmented { objectName: "live_bitrate"; Layout.fillWidth: true; stretch: true; enabled: !page.casting; opacity: enabled ? 1 : 0.5; name: Store.s.live_rate; options: [3, 4.5, 6, 8].map(n => ({ key: n, label: Fmt.n(n, n % 1 ? 1 : 0) })); current: page.o.bitrate; onPicked: key => page.live.setOption("bitrate", key) }
                }
                Note { visible: page.casting && page.v.broadcast === "on"; iconName: "cast"; tone: Theme.good; text: Fmt.f(Store.s.live_rate_now, { n: Fmt.n(page.v.live_rate, 1), lost: page.v.live_dropped, breaks: page.v.live_breaks }) }
                Divider { visible: page.v.virtual_state !== "store" }
                PanelTitle { visible: page.v.virtual_state !== "store"; title: Store.s.live_virtual_title; text: Store.s.live_virtual_text }
                Note { visible: page.v.virtual_state === "unsupported"; text: Fmt.t(Store.s.live_virtual_none) }
                GButton { objectName: "live_virtual_install"; visible: page.v.virtual_state === "missing"; Layout.fillWidth: true; iconName: "shield-check"; busy: page.v.virtual_busy === true; text: Store.s.live_virtual_install; onTriggered: Ui.confirm({ title: Store.s.live_virtual_install, text: Store.s.live_virtual_ask, icon: "shield-check", accept: Store.s.live_virtual_go, run: () => page.live.installCamera(true) }) }
                RowLayout {
                    visible: page.v.virtual_state === "ready"
                    Layout.fillWidth: true
                    AppText { Layout.fillWidth: true; text: page.v.virtual === "used" ? Store.s.live_used : page.v.virtual === "on" ? Store.s.live_virtual_on : page.on ? Store.s.live_virtual_off : Store.s.live_virtual_wait; wrapMode: Text.Wrap; elide: Text.ElideNone }
                    GSwitch { objectName: "live_virtual"; name: Store.s.live_virtual_title; enabled: page.on; opacity: enabled ? 1 : 0.5; checked: page.v.virtual === "on" || page.v.virtual === "used"; onFlipped: on => page.live.virtual(on) }
                }
                GButton { objectName: "live_virtual_remove"; visible: page.v.virtual_state === "ready"; kind: "quiet"; tall: 38; busy: page.v.virtual_busy === true; text: Store.s.live_virtual_remove; onTriggered: page.live.installCamera(false) }
            }
        }
    }

    Component {
        id: files
        ListView {
            id: list
            FollowFocus { area: list }
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: page.live.recordings.length
            spacing: 4
            T.ScrollBar.vertical: GScrollBar {}
            AppText { visible: list.count === 0; anchors.centerIn: parent; width: parent.width - 40; text: Store.s.live_files_empty; color: Theme.textSoft; wrapMode: Text.Wrap; elide: Text.ElideNone; horizontalAlignment: Text.AlignHCenter }
            delegate: ColumnLayout {
                id: row
                required property int index
                readonly property var file: page.live.recordings[index] || ({})
                width: ListView.view.width - 14
                spacing: 4
                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: 10
                    spacing: 4
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        AppText { Layout.fillWidth: true; text: row.file.raw ? Store.s.live_file_raw : Store.s.live_file_done; font.weight: Font.Medium }
                        AppText { Layout.fillWidth: true; text: (row.file.when || "") + "   ·   " + (row.file.size || ""); size: Theme.small; color: Theme.textFaint }
                    }
                    GIconButton { objectName: "live_file_" + row.index + "_edit"; visible: !!row.file.raw; iconName: "wand-sparkles"; tip: Store.s.live_file_edit; onTriggered: page.live.edit(row.file.path) }
                    GIconButton { objectName: "live_file_" + row.index + "_play"; iconName: "play"; tip: Store.s.play_file; onTriggered: app.openPath(row.file.path) }
                    GIconButton { objectName: "live_file_" + row.index + "_folder"; iconName: "folder-open"; tip: Store.s.show_folder; onTriggered: app.revealPath(row.file.path) }
                }
                Divider { Layout.topMargin: 6 }
            }
        }
    }
}
