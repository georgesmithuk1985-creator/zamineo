import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

ColumnLayout {
    id: root
    spacing: 16
    PanelTitle { title: Store.s.your_video; text: Store.project.source_missing ? "" : Store.s.your_video_text }
    Rectangle {
        visible: !!Store.project.source_missing
        Layout.fillWidth: true
        implicitHeight: lost.implicitHeight + 32
        radius: Theme.r3
        color: Theme.alpha(Theme.bad, 0.08)
        border.width: 1
        border.color: Theme.alpha(Theme.bad, 0.35)
        ColumnLayout {
            id: lost
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 16 }
            spacing: 10
            Note { iconName: "triangle-alert"; tone: Theme.bad; text: Store.s.source_missing }
            GButton { objectName: "step1_relink"; text: Store.s.relink; iconName: "search"; onTriggered: Ui.relink() }
        }
    }
    component Fact: RowLayout {
        property string label: ""
        property string value: ""
        visible: value !== ""
        Layout.fillWidth: true
        AppText { text: parent.label; color: Theme.textFaint; Layout.preferredWidth: 104 }
        AppText { text: parent.value; font.weight: Font.Medium; Layout.fillWidth: true }
    }
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 11
        Fact { label: Store.s.fact_size; value: Store.info.width ? Fmt.size(Store.info.width, Store.info.height) : "" }
        Fact { label: Store.s.fact_time; value: Fmt.t(Store.info.duration_text) }
        Fact { label: Store.s.fact_fps; value: Store.info.fps ? Fmt.f(Store.s.fps_value, { n: Number(Store.fps.toFixed(2)) }) + (Store.info.vfr ? " (" + Store.s.fps_varies + ")" : "") : "" }
        Fact { label: Store.s.fact_colour; value: Store.info.dolby_vision ? "Dolby Vision HDR" : Store.info.hdr ? "HDR" : Store.s.colour_standard }
        Fact { label: Store.s.fact_sound; value: Store.info.audio ? Store.s.sound_kept : Store.s.sound_none }
        Fact { visible: Store.pro && !!Store.info.codec; label: Store.s.fact_codec; value: Store.info.codec || "" }
    }
    Note { objectName: "sound_note"; text: Fmt.t(Store.info.note) }
    Note { iconName: "shield-check"; tone: Theme.good; text: Store.s.original_safe }
    Item { Layout.fillHeight: true }
    GButton { objectName: "step1_other_video"; Layout.fillWidth: true; kind: "quiet"; text: Store.s.other_video; iconName: "refresh-cw"; onTriggered: Ui.pickVideo() }
    GButton { objectName: "step1_next"; Layout.fillWidth: true; kind: "primary"; tall: 52; text: Store.s.next_studio; iconName: "arrow-right"; iconLast: true; directional: true; blockedReason: Store.stepBlocked(2); onTriggered: app.goStep(2) }
}
