pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import "../theme"
import "../components"

// Suspicious moments, or the hand correction tool.
ColumnLayout {
    id: root
    property var core
    property var brush
    property bool fixing: false
    property var selected: null
    property int span: 12
    readonly property var open: Store.issues.filter(i => i.status === "open")
    readonly property var closed: Store.issues.filter(i => i.status !== "open")
    readonly property var rows: open.concat(closed)
    signal fix(bool on)
    spacing: 12

    function leave() { root.brush.clear(); root.fix(false) }
    function jump(issue) {
        selected = issue.id
        if (core.holds(issue.frame)) core.seekFrame(issue.frame)
        else Ui.say("info", Store.s.outside_preview)
    }

    // ---- list ----
    ColumnLayout {
        visible: !root.fixing
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            PanelTitle { title: Store.s.moments; text: Store.project.qc && Store.project.qc.summary ? Fmt.t(Store.project.qc.summary) : Store.s.moments_text }
            GIconButton { objectName: "step4_check_again"; Layout.alignment: Qt.AlignTop; iconName: "refresh-cw"; tone: Theme.textSoft; tip: Store.s.check_again; blockedReason: Store.queued(["check"]); onTriggered: app.runQualityCheck() }
        }
        Note {
            iconName: "scissors"
            readonly property int frames: Store.project.pack_frames || 0
            text: frames > 0 && frames < Store.info.frames ? Fmt.f(Store.s.part_shown, { a: Fmt.clock(Store.project.pack_start_frame / Store.fps), b: Fmt.clock((Store.project.pack_start_frame + frames) / Store.fps) }) : ""
        }
        Item {
            visible: root.rows.length === 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            Column {
                anchors.centerIn: parent
                width: parent.width - 30
                spacing: 10
                Icon { anchors.horizontalCenter: parent.horizontalCenter; name: "circle-check"; size: 40; stroke: "1.3"; tone: Theme.good }
                AppText { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: Store.project.qc && Store.project.qc.checked_frames ? Store.s.moments_none : Store.s.moments_not_checked; color: Theme.textSoft; wrapMode: Text.Wrap }
            }
        }
        ListView {
            id: list
            visible: root.rows.length > 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: -8
            Layout.rightMargin: -8
            clip: true
            spacing: 2
            boundsBehavior: Flickable.StopAtBounds
            model: root.rows.length
            T.ScrollBar.vertical: GScrollBar {}
            delegate: T.ItemDelegate {
                id: row
                required property int index
                readonly property var issue: root.rows[index] || ({})
                readonly property bool live: issue.status === "open"
                readonly property bool on: root.selected === issue.id
                objectName: "issue_" + index
                width: ListView.view.width
                height: words.implicitHeight + 22 + (on && live ? 42 : 0)
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                Accessible.name: (issue.kind_text || "") + " " + (issue.time_text || "")
                Keys.onReturnPressed: click()
                onClicked: root.jump(issue)
                Behavior on height { NumberAnimation { duration: Theme.smooth; easing.type: Easing.OutCubic } }
                background: Rectangle { radius: 13; color: row.on ? Theme.fillHover : row.hovered ? Theme.fill : "transparent"; FocusRing { control: row; around: 13; anchors.margins: 0 } }
                contentItem: Item {
                    clip: true
                    Rectangle { id: bar; width: 4; radius: 2; x: 0; anchors { left: parent.left; leftMargin: 10; top: parent.top; topMargin: 13 } height: words.implicitHeight - 4; color: row.live ? Theme.severity(row.issue.severity) : Theme.lineStrong }
                    ColumnLayout {
                        id: words
                        anchors { left: bar.right; leftMargin: 12; right: parent.right; rightMargin: 12; top: parent.top; topMargin: 11 }
                        spacing: 3
                        RowLayout {
                            Layout.fillWidth: true
                            AppText { Layout.fillWidth: true; text: Fmt.t(row.issue.kind_text); font.weight: Font.Medium; color: row.live ? Theme.text : Theme.textFaint }
                            AppText { text: row.issue.time_text ? Fmt.ltr(Fmt.t(row.issue.time_text)) : ""; size: Theme.small; color: row.live ? Theme.accentHigh : Theme.textFaint; font.weight: Font.Medium }
                        }
                        AppText { Layout.fillWidth: true; text: row.live ? Fmt.t(row.issue.measured_text) : row.issue.status === "fixed" ? Store.s.status_fixed : Store.s.status_ignored; size: Theme.small; color: Theme.textFaint; wrapMode: Text.Wrap; maximumLineCount: 2 }
                    }
                    Row {
                        visible: row.on && row.live
                        anchors { left: bar.right; leftMargin: 8; top: words.bottom; topMargin: 6 }
                        spacing: 2
                        GButton { objectName: "issue_fix"; kind: "quiet"; tall: 34; font.pixelSize: Theme.small; iconName: "brush"; text: Store.s.fix_here; onTriggered: { root.jump(row.issue); root.fix(true) } }
                        GButton { objectName: "issue_reprocess"; kind: "quiet"; tall: 34; font.pixelSize: Theme.small; iconName: "refresh-cw"; text: Store.s.reprocess; tip: Store.s.reprocess_tip; blockedReason: Store.queued(["reprocess"]); onTriggered: app.reprocessIssue(row.issue.id) }
                        GButton { objectName: "issue_ignore"; kind: "quiet"; tall: 34; font.pixelSize: Theme.small; iconName: "eye-off"; text: Store.s.ignore; onTriggered: app.ignoreIssue(row.issue.id) }
                    }
                }
            }
        }
        GButton {
            objectName: "step4_refresh"
            visible: !!Store.project.pack_stale
            Layout.fillWidth: true
            tall: 42
            iconName: "refresh-cw"
            text: Store.s.refresh_pack
            tip: Store.s.refresh_pack_tip
            blockedReason: Store.queued(["repack"])
            onTriggered: app.refreshPack()
        }
        GButton { objectName: "step4_fix"; Layout.fillWidth: true; tall: 42; iconName: "brush"; text: Store.s.fix_by_hand; blockedReason: root.core.ready ? "" : Store.s.player_loading; onTriggered: root.fix(true) }
        GButton { objectName: "step4_next"; Layout.fillWidth: true; kind: "primary"; tall: 52; text: Store.s.next_export; iconName: "arrow-right"; iconLast: true; directional: true; blockedReason: Store.stepBlocked(5); onTriggered: app.goStep(5) }
    }

    // ---- hand correction ----
    ColumnLayout {
        visible: root.fixing
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 14
        PanelTitle { title: Store.s.fix_by_hand; text: Store.s.fix_text }
        Segmented {
            objectName: "corrector_mode"
            Layout.fillWidth: true
            stretch: true
            tall: 44
            name: Store.s.brush
            options: [{ key: "keep", label: Store.s.brush_keep, icon: "brush", tip: Store.s.brush_keep_tip }, { key: "remove", label: Store.s.brush_remove, icon: "eraser", tip: Store.s.brush_remove_tip }]
            current: root.brush ? root.brush.mode : "keep"
            onPicked: key => root.brush.mode = key
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0
            RowLayout { Layout.fillWidth: true; AppText { text: Store.s.brush_size; color: Theme.textSoft; Layout.fillWidth: true } AppText { text: Fmt.n(size.value * 1000); color: Theme.textSoft } }
            GSlider { objectName: "corrector_size"; id: size; Layout.fillWidth: true; name: Store.s.brush_size; from: 0.004; to: 0.12; value: root.brush ? root.brush.radius : 0.03; onMoved: root.brush.radius = value }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0
            RowLayout { Layout.fillWidth: true; AppText { text: Store.s.brush_span; color: Theme.textSoft; Layout.fillWidth: true } AppText { text: Fmt.f(Store.s.n_frames_both, { n: Math.round(spread.value) }); color: Theme.textSoft } }
            GSlider { objectName: "corrector_span"; id: spread; Layout.fillWidth: true; name: Store.s.brush_span; from: 0; to: 90; stepSize: 1; value: root.span; onMoved: root.span = Math.round(value) }
            AppText { Layout.fillWidth: true; text: Store.s.brush_span_text; size: Theme.small; color: Theme.textFaint; wrapMode: Text.Wrap; elide: Text.ElideNone }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            readonly property string none: root.brush && root.brush.strokes.length ? "" : Store.s.blocked_no_strokes
            GButton { objectName: "corrector_undo"; Layout.fillWidth: true; iconName: "undo-2"; text: Store.s.undo; blockedReason: parent.none; onTriggered: root.brush.undo() }
            GButton { objectName: "corrector_clear"; Layout.fillWidth: true; iconName: "eraser"; text: Store.s.clear; blockedReason: parent.none; onTriggered: root.brush.clear() }
        }
        AppText { visible: Store.corrections.length > 0; text: Store.s.corrections; strong: true; Layout.topMargin: 6 }
        ListView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: Store.corrections.length
            boundsBehavior: Flickable.StopAtBounds
            T.ScrollBar.vertical: GScrollBar {}
            delegate: Item {
                id: fixed
                required property int index
                readonly property var c: Store.corrections[index] || ({})
                width: ListView.view.width
                height: 40
                RowLayout {
                anchors { fill: parent; rightMargin: 14 }
                spacing: 10
                Rectangle { implicitWidth: 8; implicitHeight: 8; radius: 4; color: fixed.c.mode === "remove" ? Theme.bad : fixed.c.mode === "keep" ? Theme.good : Theme.warn }
                AppText { text: fixed.c.mode === "remove" ? Store.s.brush_remove : fixed.c.mode === "keep" ? Store.s.brush_keep : Store.s.brush_mixed; Layout.fillWidth: true }
                AppText { text: Fmt.ltr(Fmt.t(fixed.c.time_text)); size: Theme.small; color: Theme.textFaint }
                GIconButton { objectName: "correction_undo_" + fixed.index; side: 32; glyph: 16; iconName: "undo-2"; tone: Theme.textSoft; tip: Store.s.undo_correction; onTriggered: app.undoCorrection(fixed.c.id) }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            GButton { objectName: "corrector_done"; kind: "quiet"; tall: 48; text: Store.s.done; onTriggered: root.brush.strokes.length ? Ui.confirm({ title: Store.s.discard_strokes, text: Store.s.discard_strokes_text, accept: Store.s.discard, danger: true, icon: "brush", run: root.leave }) : root.leave() }
            GButton {
                objectName: "corrector_apply"
                Layout.fillWidth: true
                kind: "primary"
                tall: 48
                text: Store.s.apply
                iconName: "check"
                blockedReason: !root.brush || !root.brush.strokes.length ? Store.s.blocked_no_strokes : Store.jobMine ? Store.s.blocked_busy : ""
                onTriggered: { app.applyCorrection(root.core.frame, root.brush.json(), root.span); root.brush.clear() }
            }
        }
    }
}
