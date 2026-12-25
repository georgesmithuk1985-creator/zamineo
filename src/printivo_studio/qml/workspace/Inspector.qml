pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import "../theme"
import "../components"

// Pro mode: every look value and the processing choices.
ColumnLayout {
    id: root
    spacing: 8
    function touched(keys) { return keys.some(k => Math.abs(Store.lookValue(k) - Store.lookDefault(k)) > 0.004) }

    RowLayout {
        Layout.fillWidth: true
        AppText { text: Store.s.adjust_text; size: Theme.small; color: Theme.textFaint; Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone }
        GButton { objectName: "look_reset_all"; kind: "quiet"; tall: 34; font.pixelSize: Theme.small; iconName: "rotate-ccw"; text: Store.s.reset_all; tip: Store.s.reset_all_tip; onTriggered: { Ui.lookTouched(); app.resetLook() } }
    }
    PageScroll {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.leftMargin: -10
        Layout.rightMargin: -17
        gutter: 7
        ColumnLayout {
            x: 10
            width: parent.width - 20
            spacing: 0

            Group {
                key: "engine"
                title: Store.s.g_engine
                iconName: "cpu"
                Segmented {
                    objectName: "quality"
                    Layout.fillWidth: true
                    stretch: true
                    name: Store.s.quality
                    options: Store.qualityPresets.map(q => ({ key: q.key, label: q.name, tip: q.description }))
                    current: Store.project.quality_preset
                    onPicked: key => app.setQualityPreset(key)
                }
                AppText { readonly property var q: Store.qualityPresets.find(x => x.key === Store.project.quality_preset); visible: !!q; text: q ? Fmt.t(q.description) : ""; Layout.fillWidth: true; size: Theme.small; color: Theme.textFaint; wrapMode: Text.Wrap; elide: Text.ElideNone }
                Repeater {
                    model: Store.engines.length
                    T.RadioButton {
                        id: engine
                        required property int index
                        readonly property var e: Store.engines[index] || ({})
                        readonly property bool cloud: e.where === "cloud"
                        objectName: "engine_" + e.key
                        checked: Store.project.engine === e.key
                        Layout.fillWidth: true
                        implicitHeight: words.implicitHeight + 24
                        hoverEnabled: true
                        focusPolicy: Qt.StrongFocus
                        Accessible.name: e.name || ""
                        Accessible.description: e.reason || e.description || ""
                        onClicked: { if (e.available) app.setEngine(e.key); else hint.now(); checked = Qt.binding(() => Store.project.engine === e.key) }
                        HoverTip { id: hint; text: engine.e.available ? (engine.cloud ? Store.s.cloud_engine_tip : "") : Fmt.t(engine.e.reason); active: engine.hovered }
                        background: Rectangle { radius: Theme.r2; color: engine.checked ? Theme.accentFill : engine.hovered ? Theme.fillHover : Theme.fill; border.width: 1; border.color: engine.checked ? Theme.accentLine : Theme.line; FocusRing { control: engine } }
                        contentItem: Item {
                            opacity: engine.e.available ? 1 : 0.6
                            ColumnLayout {
                                id: words
                                anchors { left: parent.left; right: parent.right; margins: 13; verticalCenter: parent.verticalCenter }
                                spacing: 3
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    Icon { visible: engine.cloud; name: "cloud"; size: 16; tone: Theme.calm }
                                    AppText { text: engine.e.name || ""; font.weight: Font.Medium; Layout.fillWidth: true }
                                    AppText { visible: !!engine.e.recommended; text: Store.s.suggested; size: Theme.small; color: Theme.accentHigh }
                                }
                                AppText { Layout.fillWidth: true; text: engine.e.available ? Fmt.t(engine.e.description) : Fmt.t(engine.e.reason); size: Theme.small; color: Theme.textFaint; wrapMode: Text.Wrap; elide: Text.ElideNone }
                                AppText { Layout.fillWidth: true; text: Store.s.license + ": " + (engine.e.license || ""); size: Theme.small; color: Theme.textFaint }
                            }
                        }
                    }
                }
                GButton {
                    objectName: "engine_price"
                    readonly property var chosen: Store.engines.find(e => e.key === Store.project.engine)
                    visible: !!chosen && chosen.where === "cloud"
                    Layout.fillWidth: true
                    iconName: "receipt"
                    text: Store.s.ask_price
                    tip: Store.s.cloud_engine_tip
                    onTriggered: app.requestCloudQuote(chosen.key)
                }
                Note { iconName: "refresh-cw"; text: Store.project.has_alpha ? Store.s.engine_needs_run : "" }
            }
            Group {
                key: "edge"
                title: Store.s.g_edge
                iconName: "scan-face"
                open: true
                touched: root.touched(["edge_shift", "edge_soft", "hair_detail"])
                LookSlider { Layout.fillWidth: true; key: "edge_shift"; label: Store.s.edge_shift; tip: Store.s.edge_shift_tip; from: -1 }
                LookSlider { Layout.fillWidth: true; key: "edge_soft"; label: Store.s.edge_soft; tip: Store.s.edge_soft_tip }
                LookSlider { Layout.fillWidth: true; key: "hair_detail"; label: Store.s.hair_detail; tip: Store.s.hair_detail_tip }
            }
            Group {
                key: "stable"
                title: Store.s.g_stable
                iconName: "activity"
                touched: root.touched(["temporal"])
                LookSlider { Layout.fillWidth: true; key: "temporal"; label: Store.s.temporal; tip: Store.s.temporal_tip }
            }
            Group {
                key: "studio"
                title: Store.s.g_studio
                iconName: "image"
                touched: root.touched(["bg_scale", "bg_x", "bg_y", "bg_blur", "bg_persp_x", "bg_persp_y"])
                LookSlider { Layout.fillWidth: true; key: "bg_scale"; label: Store.s.scale; tip: Store.s.bg_scale_tip; from: 1; to: 2 }
                LookSlider { Layout.fillWidth: true; key: "bg_x"; physical: true; label: Store.s.pos_x; tip: Store.s.bg_x_tip; from: -1 }
                LookSlider { Layout.fillWidth: true; key: "bg_y"; label: Store.s.pos_y; tip: Store.s.bg_y_tip; from: -1 }
                LookSlider { Layout.fillWidth: true; key: "bg_persp_x"; physical: true; label: Store.s.persp_x; tip: Store.s.persp_x_tip; from: -1 }
                LookSlider { Layout.fillWidth: true; key: "bg_persp_y"; label: Store.s.persp_y; tip: Store.s.persp_y_tip; from: -1 }
                LookSlider { Layout.fillWidth: true; key: "bg_blur"; label: Store.s.softness; tip: Store.s.bg_blur_tip }
            }
            Group {
                key: "person"
                title: Store.s.g_person
                iconName: "person-standing"
                touched: root.touched(["fg_scale", "fg_x", "fg_y"])
                LookSlider { Layout.fillWidth: true; key: "fg_scale"; label: Store.s.scale; tip: Store.s.fg_scale_tip; from: 0.5; to: 1.5 }
                LookSlider { Layout.fillWidth: true; key: "fg_x"; physical: true; label: Store.s.pos_x; tip: Store.s.fg_x_tip; from: -0.5; to: 0.5 }
                LookSlider { Layout.fillWidth: true; key: "fg_y"; label: Store.s.pos_y; tip: Store.s.fg_y_tip; from: -0.5; to: 0.5 }
            }
            Group {
                key: "light"
                title: Store.s.g_light
                iconName: "sun"
                touched: root.touched(["color_match", "relight", "relight_angle", "exposure", "temperature", "light_wrap"])
                LookSlider { Layout.fillWidth: true; key: "color_match"; label: Store.s.color_match; tip: Store.s.color_match_tip }
                LookSlider { Layout.fillWidth: true; key: "relight"; label: Store.s.relight; tip: Store.s.relight_tip }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 16
                    Dial {
                        id: dial
                        angle: Store.lookValue("relight_angle")
                        power: 0.25 + 0.75 * Store.lookValue("relight")
                        opacity: Store.lookValue("relight") > 0.004 ? 1 : 0.5
                        onTurned: a => { angle = a; Ui.lookTouched(); if (!slow.running) { app.setLook("relight_angle", a); slow.start() } }
                        onReleased: app.setLook("relight_angle", angle)
                        Timer { id: slow; interval: 80 }
                        Connections { target: Store; function onLookChanged() { dial.angle = Store.lookValue("relight_angle") } }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        AppText { text: Store.s.light_angle; color: Theme.textSoft }
                        AppText { text: Fmt.ltr((dial.angle < 0 ? "\u2212" : "") + Fmt.n(Math.abs(dial.angle)) + "°"); size: Theme.heading; strong: true }
                        AppText { Layout.fillWidth: true; text: Store.lookValue("relight") > 0.004 ? Store.s.light_angle_text : Store.s.light_angle_off; size: Theme.small; color: Theme.textFaint; wrapMode: Text.Wrap; elide: Text.ElideNone }
                    }
                }
                LookSlider { Layout.fillWidth: true; key: "exposure"; label: Store.s.exposure; tip: Store.s.exposure_tip; from: -1 }
                LookSlider { Layout.fillWidth: true; key: "temperature"; label: Store.s.temperature; tip: Store.s.temperature_tip; from: -1 }
                LookSlider { Layout.fillWidth: true; key: "light_wrap"; label: Store.s.light_wrap; tip: Store.s.light_wrap_tip }
            }
            Group {
                key: "shadow"
                title: Store.s.g_shadow
                iconName: "contrast"
                touched: root.touched(["shadow"])
                LookSlider { Layout.fillWidth: true; key: "shadow"; label: Store.s.shadow; tip: Store.s.shadow_tip }
            }
            Group {
                key: "height"
                title: Store.s.g_height
                iconName: "scan"
                Segmented {
                    objectName: "height"
                    Layout.fillWidth: true
                    stretch: true
                    latin: true
                    name: Store.s.g_height
                    options: [720, 1080, 2160].map(h => ({ key: h, label: h === 2160 ? "4K" : Fmt.n(h) }))
                    current: Store.project.processing_height
                    onPicked: key => app.setProcessingHeight(key)
                }
                AppText { Layout.fillWidth: true; visible: text !== ""; text: Fmt.t(Store.project.size_note); size: Theme.small; color: Theme.textSoft; wrapMode: Text.Wrap; elide: Text.ElideNone }
                AppText { Layout.fillWidth: true; text: Store.s.height_text; size: Theme.small; color: Theme.textFaint; wrapMode: Text.Wrap; elide: Text.ElideNone }
            }
        }
    }
    GButton {
        objectName: "look_refresh"
        visible: Store.step === 4 || !!Store.project.pack_stale
        Layout.fillWidth: true
        kind: Store.project.pack_stale ? "primary" : "glass"
        tall: 46
        iconName: "refresh-cw"
        text: Store.s.refresh_pack
        tip: Store.s.refresh_pack_tip
        blockedReason: !Store.project.has_alpha ? Store.s.blocked_no_alpha : !Store.project.pack_stale ? Store.s.pack_fresh : Store.queued(["repack"])
        onTriggered: app.refreshPack()
    }
}
