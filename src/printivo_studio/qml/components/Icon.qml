import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import "../theme"

// name: Lucide icon. directional: arrow-like icons flip in right-to-left layouts.
Image {
    property string name: ""
    property real size: 20
    property color tone: Theme.text
    property string stroke: "1.75"
    property bool directional: false
    width: size
    height: size
    Layout.preferredWidth: size        // the implicit size is in device pixels
    Layout.preferredHeight: size
    source: name ? "image://icon/" + name + "/" + Theme.hex(tone) + "/" + stroke : ""
    sourceSize: Qt.size(Math.ceil(size * Screen.devicePixelRatio), Math.ceil(size * Screen.devicePixelRatio))
    mirror: directional && Store.rtl
    smooth: true
}
