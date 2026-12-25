import QtQuick
import QtQuick.Effects
import QtQuick.Layouts
import QtQuick.Window
import QtMultimedia
import "../theme"
import "../components"

// Large view of one studio: drag to place, sliders for size, position and softness.
GDialog {
    id: root
    property var uid
    readonly property var item: Store.backgrounds.find(b => b.id === uid) || ({})
    readonly property bool moving: item.kind === "video"
    function show(id) {
        uid = id
        size.value = item.scale || 1; px.value = item.x || 0; py.value = item.y || 0; soft.value = item.blur || 0
        open()
    }
    function save() { app.adjustBackground(uid, size.value, px.value, py.value, soft.value) }
    title: item.name || ""
    width: Math.min(1180, (parent ? parent.width : 1180) - 80)
    onItemChanged: if (opened && !item.id) close()

    component Slide: ColumnLayout {
        id: slide
        property string key: ""
        property alias from: bar.from
        property alias to: bar.to
        property alias value: bar.value
        property string label: ""
        property string shown: ""
        property real standard: 0
        spacing: 0
        Layout.fillWidth: true
        RowLayout {
            Layout.fillWidth: true
            AppText { text: slide.label; color: Theme.textSoft; Layout.fillWidth: true }
            AppText { text: slide.shown; font.weight: Font.Medium; color: Math.abs(bar.value - slide.standard) > 0.004 ? Theme.accentHigh : Theme.textSoft }
        }
        GSlider {
            objectName: "editor_" + slide.key
            id: bar
            LayoutMirroring.enabled: Store.rtl && slide.key !== "x"
            Layout.fillWidth: true
            name: slide.label
            bipolar: from < 0
            stepSize: 0.01
            onPressedChanged: if (!pressed) root.save()
            TapHandler { onDoubleTapped: { bar.value = slide.standard; root.save() } }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 26

        // preview
        Rectangle {
            id: frame
            Layout.fillWidth: true
            Layout.preferredHeight: width * 9 / 16
            color: Theme.well
            clip: true
            Item {
                id: view
                width: frame.width
                height: frame.height
                LayoutMirroring.enabled: false
                layer.enabled: soft.value > 0.004
                layer.effect: MultiEffect { autoPaddingEnabled: false; blurEnabled: true; blurMax: 64; blur: Math.min(1, soft.value * view.height * 0.075 / 64) }
                Image {
                    id: still
                    visible: !root.moving
                    source: root.opened && !root.moving ? root.item.url || "" : ""
                    asynchronous: true
                    fillMode: Image.PreserveAspectCrop
                    sourceSize.width: 1920
                    width: view.width
                    height: view.height
                    scale: size.value
                    x: px.value * width * (scale - 1) / 2
                    y: py.value * height * (scale - 1) / 2
                }
                VideoOutput {
                    visible: root.moving
                    fillMode: VideoOutput.PreserveAspectCrop
                    id: clip
                    width: view.width
                    height: view.height
                    scale: size.value
                    x: px.value * width * (scale - 1) / 2
                    y: py.value * height * (scale - 1) / 2
                }
                MediaPlayer { source: root.opened && root.moving ? root.item.url || "" : ""; videoOutput: clip; loops: MediaPlayer.Infinite; onMediaStatusChanged: if (mediaStatus === MediaPlayer.LoadedMedia) play() }
            }
            MouseArea {
                objectName: "editor_picture"
                property real sx; property real sy; property real ox; property real oy
                anchors.fill: parent
                cursorShape: size.value > 1.004 ? (pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor) : Qt.ArrowCursor
                onPressed: mouse => { sx = mouse.x; sy = mouse.y; ox = px.value; oy = py.value }
                onPositionChanged: mouse => {
                    const room = (size.value - 1) / 2
                    if (room < 0.002) return
                    px.value = Math.max(-1, Math.min(1, ox + (mouse.x - sx) / (width * room)))
                    py.value = Math.max(-1, Math.min(1, oy + (mouse.y - sy) / (height * room)))
                }
                onReleased: root.save()
                onWheel: wheel => { size.value = Math.max(1, Math.min(2, size.value + wheel.angleDelta.y / 2400)); late.restart() }
                Timer { id: late; interval: 350; onTriggered: root.save() }
            }
        }

        ColumnLayout {
            Layout.preferredWidth: 292
            Layout.maximumWidth: 292
            Layout.fillHeight: true
            spacing: 14
            Slide { id: size; key: "scale"; label: Store.s.scale; from: 1; to: 2; value: 1; standard: 1; shown: Fmt.percent(value) }
            Slide { id: px; key: "x"; label: Store.s.pos_x; from: -1; to: 1; value: 0; shown: Fmt.signed(value); opacity: size.value > 1.004 ? 1 : 0.45; enabled: size.value > 1.004 }
            Slide { id: py; key: "y"; label: Store.s.pos_y; from: -1; to: 1; value: 0; shown: Fmt.signed(value); opacity: size.value > 1.004 ? 1 : 0.45; enabled: size.value > 1.004 }
            AppText { visible: size.value <= 1.004; Layout.fillWidth: true; Layout.topMargin: -6; text: Store.s.position_needs_scale; size: Theme.small; color: Theme.textFaint; wrapMode: Text.Wrap; elide: Text.ElideNone }
            Slide { id: soft; key: "blur"; label: Store.s.softness; from: 0; to: 1; value: 0; shown: Fmt.n(value * 100) }
            Divider {}
            RowLayout {
                Layout.fillWidth: true
                AppText { text: Store.s.category; color: Theme.textSoft; Layout.preferredWidth: 78 }
                GCombo { objectName: "editor_category"; Layout.fillWidth: true; name: Store.s.category; options: Store.categories.map(c => ({ key: c.id, label: c.name })); current: root.item.category; onPicked: key => app.setBackgroundCategory(root.uid, key) }
            }
            AppText {
                Layout.fillWidth: true
                text: Fmt.size(root.item.width || 0, root.item.height || 0) + "  ·  " + (root.moving ? Store.s.kind_video : Store.s.kind_image) + (root.item.license ? "\n" + Store.s.license + ": " + root.item.license : "")
                size: Theme.small
                color: Theme.textFaint
                wrapMode: Text.Wrap
                elide: Text.ElideNone
            }
            Item { Layout.fillHeight: true }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                GButton {
                    objectName: "editor_use"
                    Layout.fillWidth: true
                    kind: "primary"; tall: 46
                    text: Store.project.background_id === root.uid ? Store.s.in_use : Store.s.use_studio
                    iconName: "check"
                    blockedReason: !Store.hasProject ? Store.s.blocked_no_project : Store.project.background_id === root.uid ? Store.s.already_in_use : ""
                    onTriggered: { app.selectBackground(root.uid); root.close() }
                }
                GIconButton { objectName: "editor_favourite"; side: 46; iconName: "star"; on: !!root.item.favorite; tip: root.item.favorite ? Store.s.unfavourite : Store.s.favourite; onTriggered: app.toggleFavorite(root.uid) }
                GIconButton { objectName: "editor_reset"; side: 46; iconName: "rotate-ccw"; tip: Store.s.reset_view; onTriggered: { size.value = 1; px.value = 0; py.value = 0; soft.value = 0; root.save() } }
            }
        }
    }
}
