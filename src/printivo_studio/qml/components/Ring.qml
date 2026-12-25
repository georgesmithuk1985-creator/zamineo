import QtQuick
import QtQuick.Shapes
import "../theme"

// Progress ring. value 0..1
Item {
    id: root
    property real value: 0
    property real thick: 8
    property bool resting: false
    property real shown: value
    implicitWidth: 180
    implicitHeight: width
    Behavior on shown { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeWidth: root.thick
            strokeColor: Theme.fillHover
            fillColor: "transparent"
            PathAngleArc { centerX: root.width / 2; centerY: root.height / 2; radiusX: (root.width - root.thick) / 2; radiusY: (root.width - root.thick) / 2; startAngle: 0; sweepAngle: 360 }
        }
        ShapePath {
            strokeWidth: root.thick
            strokeColor: root.resting ? Theme.textFaint : Theme.accent
            capStyle: ShapePath.RoundCap
            fillColor: "transparent"
            PathAngleArc { centerX: root.width / 2; centerY: root.height / 2; radiusX: (root.width - root.thick) / 2; radiusY: (root.width - root.thick) / 2; startAngle: -90; sweepAngle: Math.max(0.5, Math.min(1, root.shown) * 360) }
        }
    }
}
