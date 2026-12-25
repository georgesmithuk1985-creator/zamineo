import QtQuick
import "../theme"

// Asks the window's single tooltip to appear over its parent.
Item {
    id: root
    property string text: ""
    property bool active: false
    anchors.fill: parent
    function now() { if (text) Ui.tip(root, text) }
    onActiveChanged: { if (active && text) wait.restart(); else { wait.stop(); Ui.untip(root) } }
    onTextChanged: Ui.untip(root)      // the reason is gone or has changed
    onVisibleChanged: if (!visible) { wait.stop(); Ui.untip(root) }
    Component.onDestruction: Ui.untip(root)
    Timer { id: wait; interval: 480; onTriggered: root.now() }
}
