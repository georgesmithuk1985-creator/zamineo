pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import "../theme"
import "../components"

ColumnLayout {
    id: root
    property var core
    property string choice: Store.project.has_alpha ? "full" : "preview"
    readonly property bool working: Store.jobMine && Store.job.kind !== "export"
    readonly property int seconds: Math.max(1, Math.round(Math.min(Store.settings.preview_seconds || 10, Store.info.duration || 1e9)))       // a short film is its own preview
    spacing: 14

    PanelTitle {
        title: root.working ? Fmt.t(Store.job.title) : Store.s.ai_title
        text: root.working ? Store.s.ai_working_text : Store.busy ? Store.s.ai_other_text : Store.s.ai_text
    }

    component Choice: T.RadioButton {
        id: card
        property string iconName: ""
        property string note: ""
        property string time: ""
        property string badge: ""
        Layout.fillWidth: true
        implicitHeight: words.implicitHeight + 32
        hoverEnabled: true
        focusPolicy: Qt.StrongFocus
        Accessible.name: text
        Accessible.description: note + " " + time
        background: Rectangle {
            radius: Theme.r3
            color: card.checked ? Theme.accentFill : card.hovered ? Theme.fillHover : Theme.fill
            border.width: card.checked ? 2 : 1
            border.color: card.checked ? Theme.accent : Theme.line
            Behavior on color { ColorAnimation { duration: Theme.quick } }
            FocusRing { control: card; around: Theme.r3 }
        }
        contentItem: Item {
            Icon { id: glyph; name: card.iconName; size: 24; stroke: "1.5"; tone: card.checked ? Theme.accentHigh : Theme.textSoft; anchors { left: parent.left; leftMargin: 16; top: parent.top; topMargin: 18 } }
            ColumnLayout {
                id: words
                anchors { left: glyph.right; leftMargin: 14; right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter }
                spacing: 4
                RowLayout {
                    Layout.fillWidth: true
                    AppText { text: card.text; size: Theme.strong; strong: true; Layout.fillWidth: true }
                    AppText { visible: card.badge !== ""; text: card.badge; size: Theme.small; color: Theme.accentHigh }
                }
                AppText { Layout.fillWidth: true; text: card.note; color: Theme.textSoft; size: Theme.small; wrapMode: Text.Wrap; elide: Text.ElideNone }
                RowLayout {
                    visible: card.time !== ""
                    spacing: 6
                    Layout.topMargin: 3
                    Icon { name: "timer"; size: 15; tone: Theme.textFaint; Layout.alignment: Qt.AlignTop; Layout.topMargin: 3 }
                    AppText { Layout.fillWidth: true; text: card.time; size: Theme.small; color: Theme.text; wrapMode: Text.Wrap; elide: Text.ElideNone }
                }
            }
        }
    }

    PageScroll {
        id: body
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.rightMargin: -gutter
        gutter: 14
        bottomSpace: 0
        Column {
        width: parent.width
        spacing: 20
            ColumnLayout {
                visible: !root.working
                width: parent.width
                spacing: 12
                Choice {
                    objectName: "step3_preview"
                    text: Fmt.f(Store.s.short_preview, { n: root.seconds })
                    iconName: "monitor-play"
                    note: Store.s.short_preview_text
                    badge: Store.project.has_alpha ? "" : Store.s.suggested
                    time: Fmt.t(Store.estimate.preview_text)
                    checked: root.choice === "preview"
                    onClicked: root.choice = "preview"
                }
                Choice {
                    objectName: "step3_full"
                    text: Store.s.full_video
                    iconName: "film"
                    note: Store.project.full_alpha ? Store.s.full_video_done : Store.s.full_video_text
                    time: Fmt.t(Store.estimate.full_text)
                    checked: root.choice === "full"
                    onClicked: root.choice = "full"
                }
                Note { visible: root.choice === "preview" && !!root.core && root.core.ready; iconName: "clock-3"; text: root.core ? Fmt.f(Store.s.preview_from, { t: Fmt.clock(root.core.seconds) }) : "" }
                Note { visible: !Store.estimate.preview_text && !Store.estimate.full_text; iconName: "timer"; text: Store.s.no_estimate }
                Note { objectName: "slow_note"; iconName: "timer"; tone: Theme.warn; text: root.choice === "full" ? Fmt.t(Store.estimate.slow_text) : "" }
                Note { objectName: "size_note"; iconName: "scan"; text: Fmt.t(Store.project.size_note) }
                Note { iconName: "hard-drive"; text: root.choice === "full" ? Fmt.t(Store.estimate.disk_text) : "" }
                Note { iconName: "triangle-alert"; tone: Theme.bad; text: Fmt.t(Store.job.error_text) }
            }

            QueueList { prefix: "step3_queue"; width: parent.width }
        }
    }
    Note { visible: root.working; iconName: "monitor"; text: Store.s.keep_working }
    GButton {
        objectName: "step3_next"
        visible: !root.working && !!Store.project.has_alpha
        Layout.fillWidth: true
        kind: "glass"
        tall: 44
        text: Store.s.next_check
        iconName: "arrow-right"; iconLast: true; directional: true
        onTriggered: app.goStep(4)
    }
    GButton {
        objectName: "step3_start"
        visible: !root.working
        Layout.fillWidth: true
        kind: "primary"
        tall: 52
        iconName: Store.busy ? "plus" : "wand-sparkles"
        text: Store.busy ? Store.s.add_to_queue : root.choice === "preview" ? Store.s.start_preview : Store.s.start_full
        blockedReason: Store.stepBlocked(3) || Store.queued([root.choice, "cloud"])
        onTriggered: { root.core.pause(); if (root.choice === "preview") app.startPreview(root.core.frame); else app.startProcessing() }
    }
}
