import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// Picture, timeline and transport. The picture part never mirrors.
FocusScope {
    id: root
    property var core
    property string view: "before"          // side, slider, after, before, matte, still
    property var views: []                  // options for the switch above the picture, empty = no switch
    property var marks: []
    property int range: 0
    property bool fixing: false
    property bool liveReady: true           // the live picture belongs to the frame on screen
    readonly property bool live: view === "still" && !fixing && stillImage.status === Image.Ready && (liveReady || !core.ready)
    property alias brush: painter
    property real zoom: 1
    property point pan: Qt.point(0, 0)
    property real split: 0.5
    readonly property bool pair: view === "side" && !fixing
    readonly property real aspect: live ? stillImage.implicitWidth / stillImage.implicitHeight : core.aspect
    signal viewPicked(string key)
    LayoutMirroring.enabled: false
    LayoutMirroring.childrenInherit: true

    function fit() { zoom = 1; pan = Qt.point(0, 0) }
    function hold(x, y) {
        const c = one.crop
        const lx = Math.max(0, (1 - c.x / zoom) / 2 / c.x), ly = Math.max(0, (1 - c.y / zoom) / 2 / c.y)
        pan = Qt.point(Math.max(-lx, Math.min(lx, x)), Math.max(-ly, Math.min(ly, y)))
    }
    function zoomAt(qx, qy, z) {
        z = Math.max(1, Math.min(8, z))
        const tx = (qx - 0.5) / zoom - pan.x, ty = (qy - 0.5) / zoom - pan.y
        zoom = z
        hold((qx - 0.5) / z - tx, (qy - 0.5) / z - ty)
    }
    onViewChanged: hold(pan.x, pan.y)
    Keys.onSpacePressed: core.toggle()
    Keys.onLeftPressed: core.stepBy(-1)
    Keys.onRightPressed: core.stepBy(1)
    Keys.onPressed: event => {
        if (event.key === Qt.Key_F) { Ui.immersive = !Ui.immersive; event.accepted = true }
        else if (event.key === Qt.Key_0) { fit(); event.accepted = true }
        else if (event.key === Qt.Key_Plus || event.key === Qt.Key_Equal) { zoomAt(0.5, 0.5, zoom * 1.25); event.accepted = true }
        else if (event.key === Qt.Key_Minus) { zoomAt(0.5, 0.5, zoom / 1.25); event.accepted = true }
    }

    Image { id: stillImage; visible: false; source: root.view === "still" ? Store.still : ""; retainWhileLoading: true; asynchronous: true }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Ui.immersive ? 18 : 0
        spacing: 8

        Segmented {
            objectName: "view"
            visible: root.views.length > 0 && !root.fixing
            Layout.alignment: Qt.AlignHCenter
            latin: true
            name: Store.s.view
            options: root.width < 760 ? root.views.map(v => ({ key: v.key, icon: v.icon, tip: v.label })) : root.views
            current: root.view
            onPicked: key => root.viewPicked(key)
        }

        Item {
            id: room
            Layout.fillWidth: true
            Layout.fillHeight: true

            readonly property real paneWidth: (width - 10) / 2
            readonly property real paneHeight: Math.min(height, paneWidth * 1.12)
            readonly property real w: Math.min(width, height * root.aspect)

            Surface {
                id: one
                width: root.pair ? room.paneWidth : room.w
                height: root.pair ? room.paneHeight : room.w / root.aspect
                x: root.pair ? 0 : (room.width - width) / 2
                y: (room.height - height) / 2
                visible: root.core.ready || root.live
                src: root.live ? stillImage : root.core.texture
                aspect: root.aspect
                tiles: root.live ? 1 : root.core.tiles
                inset: tiles > 1 && root.core.tileHeight > 0 ? 1 / root.core.tileHeight : 0
                mode: root.fixing ? 4 : root.pair || root.live || root.view === "before" ? 0 : root.view === "after" || root.view === "still" ? (tiles > 1 ? 1 : 0) : root.view === "matte" ? 2 : 3
                split: root.split
                zoom: root.zoom
                pan: root.pan
            }
            Surface {
                id: two
                visible: root.pair && root.core.ready
                width: one.width
                height: one.height
                x: one.width + 10
                y: one.y
                src: root.core.texture
                aspect: root.aspect
                tiles: root.core.tiles
                inset: one.inset
                mode: 1
                zoom: root.zoom
                pan: root.pan
            }

            // wheel zoom, drag to move, drag the line in the before/after view
            MouseArea {
                objectName: "player_picture"
                id: hands
                x: one.x
                y: one.y
                width: root.pair ? room.width : one.width
                height: one.height
                enabled: !root.fixing && root.core.ready
                hoverEnabled: true
                property real sx; property real sy; property point from
                property bool sliding: false
                readonly property bool nearLine: root.view === "slider" && Math.abs(mouseX - root.split * width) < 24
                readonly property bool movable: root.zoom > 1.01 || one.crop.x < 0.98
                cursorShape: nearLine || sliding ? Qt.SplitHCursor : movable ? (pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor) : Qt.ArrowCursor
                function qx(x) { return root.pair ? (x % (one.width + 10)) / one.width : x / width }
                onPressed: mouse => {
                    root.forceActiveFocus()
                    sx = mouse.x; sy = mouse.y; from = root.pan
                    sliding = root.view === "slider" && (nearLine || root.zoom < 1.01)
                    if (sliding) root.split = Math.max(0.02, Math.min(0.98, mouse.x / width))
                }
                onPositionChanged: mouse => {
                    if (!pressed) return
                    if (sliding) root.split = Math.max(0.02, Math.min(0.98, mouse.x / width))
                    else if (movable) root.hold(from.x + (mouse.x - sx) / one.width / root.zoom, from.y + (mouse.y - sy) / one.height / root.zoom)
                }
                onReleased: sliding = false
                onDoubleClicked: root.zoom > 1.01 ? root.fit() : root.zoomAt(qx(mouseX), mouseY / height, 2.5)
                onWheel: wheel => root.zoomAt(qx(wheel.x), wheel.y / height, root.zoom * Math.pow(1.0015, wheel.angleDelta.y))
            }

            Item {
                visible: root.view === "slider" && !root.fixing && root.core.ready
                x: one.x + root.split * one.width - width / 2
                y: one.y
                width: 44
                height: one.height
                activeFocusOnTab: true
                Accessible.role: Accessible.Slider
                Accessible.name: Store.s.view_slider
                Keys.onLeftPressed: root.split = Math.max(0.02, root.split - 0.02)
                Keys.onRightPressed: root.split = Math.min(0.98, root.split + 0.02)
                Rectangle { width: 2; height: parent.height; anchors.horizontalCenter: parent.horizontalCenter; color: "#f7f3ee" }
                Rectangle {
                    anchors.centerIn: parent
                    width: 40
                    height: 40
                    radius: 20
                    color: Qt.rgba(0.09, 0.09, 0.10, 0.92)
                    border.width: 2
                    border.color: parent.activeFocus ? Theme.accentHigh : "#f7f3ee"
                    Row {
                        anchors.centerIn: parent
                        spacing: -3
                        Icon { name: "chevron-left"; size: 17; stroke: "2.25"; tone: Theme.onPicture }
                        Icon { name: "chevron-right"; size: 17; stroke: "2.25"; tone: Theme.onPicture }
                    }
                }
            }

            // names of the two pictures
            Badge { visible: one.visible && !root.fixing && (root.pair || (root.view === "slider" && root.split > 0.16)); solid: true; tone: Theme.textFaint; text: Store.s.label_before; x: one.x + 12; y: one.y + 12 }
            Badge { visible: one.visible && !root.fixing && (root.pair || (root.view === "slider" && root.split < 0.84)); solid: true; tone: Theme.accentHigh; text: Store.s.label_after; x: (root.pair ? two.x + two.width : one.x + one.width) - width - 12; y: one.y + 12 }

            Badge {
                visible: root.view === "still" && !root.fixing && one.visible
                solid: true
                iconName: root.live ? "sliders-horizontal" : Store.busy ? "clock-3" : "loader-circle"
                tone: Theme.accentHigh
                text: root.live ? Store.s.view_still : Store.busy ? Store.s.still_waits : Store.s.still_making
                x: one.x + 12
                y: one.y + 12
            }

            Corrector {
                id: painter
                visible: root.fixing
                enabled: root.fixing
                x: one.x
                y: one.y
                width: one.width
                height: one.height
                zoom: root.zoom
                pan: root.pan
                onZoomed: (qx, qy, factor) => root.zoomAt(qx, qy, root.zoom * factor)
                onMoved: (dx, dy) => root.hold(root.pan.x + dx / root.zoom, root.pan.y + dy / root.zoom)
            }

            Column {
                visible: !one.visible
                anchors.centerIn: parent
                spacing: 12
                Icon {
                    anchors.horizontalCenter: parent.horizontalCenter
                    name: root.core.failed ? "video-off" : root.core.loading ? "loader-circle" : "film"
                    size: 34
                    stroke: "1.4"
                    tone: Theme.textSoft
                    property real spin: 0
                    rotation: root.core.loading ? spin : 0
                    NumberAnimation on spin { running: root.core.loading && root.visible; from: 0; to: 360; duration: 1200; loops: Animation.Infinite }
                }
                AppText { width: 380; anchors.horizontalCenter: parent.horizontalCenter; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; color: Theme.textSoft; text: root.core.failed ? Store.s.player_failed : String(root.core.source) === "" ? Store.s.player_empty : Store.s.player_loading }
            }
        }

        Timeline { Layout.fillWidth: true; core: root.core; marks: root.marks; range: root.range; enabled: root.core.ready }

        // transport
        Item {
            Layout.fillWidth: true
            implicitHeight: 46
            enabled: root.core.ready
            opacity: enabled ? 1 : 0.4
            Row {
                anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                spacing: 8
                AppText { text: Fmt.clock(root.core.seconds, true); size: Theme.strong; font.weight: Font.Medium; width: Math.max(implicitWidth, 58) }
                AppText { text: "/  " + Fmt.clock((root.core.startFrame / root.core.fps) + root.core.duration / 1000); size: Theme.strong; color: Theme.textFaint }
                AppText { visible: Store.pro && root.width > 700; leftPadding: 10; text: Store.s.frame + " " + Fmt.n(root.core.frame); size: Theme.small; color: Theme.textFaint; anchors.verticalCenter: parent.verticalCenter; LayoutMirroring.enabled: false }
            }
            Row {
                anchors.centerIn: parent
                spacing: 6
                GIconButton { objectName: "player_back"; iconName: "step-back"; tip: Store.s.frame_back; anchors.verticalCenter: parent.verticalCenter; onTriggered: root.core.stepBy(-1) }
                GIconButton { objectName: "player_play"; iconName: root.core.playing ? "pause" : "play"; side: 46; glyph: 24; tip: root.core.playing ? Store.s.pause : Store.s.play; background: Rectangle { radius: 23; color: parent.hovered ? Qt.lighter(Theme.light ? Theme.accent : Theme.onPicture, 1.08) : Theme.light ? Theme.accent : Theme.onPicture; FocusRing { control: parent.parent; around: 23 } } tone: Theme.light ? Theme.accentInk : "#141414"; onTriggered: root.core.toggle() }
                GIconButton { objectName: "player_forward"; iconName: "step-forward"; tip: Store.s.frame_forward; anchors.verticalCenter: parent.verticalCenter; onTriggered: root.core.stepBy(1) }
            }
            Row {
                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                spacing: 2
                GIconButton { objectName: "player_mute"; iconName: root.core.muted || root.core.volume === 0 ? "volume-x" : "volume-2"; tip: root.core.muted ? Store.s.unmute : Store.s.mute; onTriggered: root.core.muted = !root.core.muted }
                GSlider { objectName: "player_volume"; visible: root.width > 640; name: Store.s.volume; width: 84; from: 0; to: 1; value: root.core.volume; anchors.verticalCenter: parent.verticalCenter; onMoved: { root.core.volume = value; root.core.muted = false } }
                Item { width: 8; height: 1 }
                GIconButton { objectName: "zoom_out"; iconName: "zoom-out"; tip: Store.s.zoom_out; blockedReason: root.zoom <= 1.01 ? Store.s.blocked_zoom_out : ""; onTriggered: root.zoomAt(0.5, 0.5, root.zoom / 1.5) }
                GIconButton { objectName: "zoom_fit"; iconName: "scan"; tip: Store.s.zoom_fit; on: root.zoom > 1.01; onTriggered: root.fit() }
                GIconButton { objectName: "zoom_in"; iconName: "zoom-in"; tip: Store.s.zoom_in; blockedReason: root.zoom >= 7.99 ? Store.s.blocked_zoom_in : ""; onTriggered: root.zoomAt(0.5, 0.5, root.zoom * 1.5) }
                Item { width: 8; height: 1 }
                GIconButton { objectName: "player_full_screen"; iconName: Ui.immersive ? "minimize" : "maximize"; tip: Ui.immersive ? Store.s.exit_full : Store.s.full_screen; onTriggered: Ui.immersive = !Ui.immersive }
            }
        }
    }
}
