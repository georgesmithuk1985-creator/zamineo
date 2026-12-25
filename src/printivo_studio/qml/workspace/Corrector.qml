import QtQuick
import "../theme"

// Paints keep/remove strokes. Points are kept in 0..1 picture coordinates, the radius relative to the picture height.
Item {
    id: root
    property real zoom: 1
    property point pan: Qt.point(0, 0)
    property string mode: "keep"
    property real radius: 0.03
    property var strokes: []
    property var live: null
    signal zoomed(real qx, real qy, real factor)
    signal moved(real dx, real dy)
    clip: true

    function undo() { strokes = strokes.slice(0, -1) }
    function clear() { strokes = [] }
    function json() { return JSON.stringify(strokes) }
    function toPicture(x, y) { return [Math.max(0, Math.min(1, (x / width - 0.5) / zoom + 0.5 - pan.x)), Math.max(0, Math.min(1, (y / height - 0.5) / zoom + 0.5 - pan.y))] }

    onStrokesChanged: ink.requestPaint()
    onLiveChanged: ink.requestPaint()
    onZoomChanged: ink.requestPaint()
    onPanChanged: ink.requestPaint()

    Canvas {
        id: ink
        anchors.fill: parent
        opacity: 0.62
        onPaint: {
            const c = getContext("2d")
            c.reset()
            c.lineCap = "round"
            c.lineJoin = "round"
            const X = p => ((p[0] + root.pan.x - 0.5) * root.zoom + 0.5) * width
            const Y = p => ((p[1] + root.pan.y - 0.5) * root.zoom + 0.5) * height
            for (const s of root.live ? root.strokes.concat([root.live]) : root.strokes) {
                c.strokeStyle = c.fillStyle = s.mode === "keep" ? "#7ecb9d" : "#f27d72"
                c.lineWidth = s.size * 2 * height * root.zoom
                c.beginPath()
                c.moveTo(X(s.points[0]), Y(s.points[0]))
                if (s.points.length === 1) c.lineTo(X(s.points[0]) + 0.1, Y(s.points[0]))
                for (let i = 1; i < s.points.length; i++) c.lineTo(X(s.points[i]), Y(s.points[i]))
                c.stroke()
            }
        }
    }
    MouseArea {
        objectName: "corrector_picture"
        id: hand
        property real sx; property real sy
        property bool dragging: false
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
        cursorShape: dragging ? Qt.ClosedHandCursor : Qt.BlankCursor
        onPressed: mouse => {
            sx = mouse.x; sy = mouse.y
            dragging = mouse.button !== Qt.LeftButton
            if (!dragging) root.live = { mode: root.mode, size: root.radius, points: [root.toPicture(mouse.x, mouse.y)] }
        }
        onPositionChanged: mouse => {
            if (!pressed) return
            if (dragging) { root.moved((mouse.x - sx) / width, (mouse.y - sy) / height); sx = mouse.x; sy = mouse.y; return }
            if (Math.hypot(mouse.x - sx, mouse.y - sy) < 2.5) return
            sx = mouse.x; sy = mouse.y
            root.live = { mode: root.live.mode, size: root.live.size, points: root.live.points.concat([root.toPicture(mouse.x, mouse.y)]) }
        }
        onReleased: { if (root.live) { root.strokes = root.strokes.concat([root.live]); root.live = null } dragging = false }
        onCanceled: { root.live = null; dragging = false }
        onWheel: wheel => root.zoomed(wheel.x / width, wheel.y / height, Math.pow(1.0015, wheel.angleDelta.y))
    }
    Rectangle {
        visible: hand.containsMouse && !hand.dragging
        width: root.radius * 2 * root.height * root.zoom
        height: width
        radius: width / 2
        x: hand.mouseX - width / 2
        y: hand.mouseY - height / 2
        color: "transparent"
        border.width: 2
        border.color: root.mode === "keep" ? Theme.good : Theme.bad
        Rectangle { anchors.centerIn: parent; width: 4; height: 4; radius: 2; color: parent.border.color }
    }
}
