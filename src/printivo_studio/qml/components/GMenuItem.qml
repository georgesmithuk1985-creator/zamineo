import QtQuick
import QtQuick.Templates as T
import "../theme"

T.MenuItem {
    id: root
    property string iconName: ""
    property bool danger: false
    property bool on: false
    property string blockedReason: ""      // shown under the text, the entry does nothing then
    enabled: blockedReason === ""
    implicitWidth: 212
    implicitHeight: !visible ? 0 : blockedReason ? words.implicitHeight + 20 : 40
    hoverEnabled: true
    Accessible.name: text
    Accessible.description: blockedReason
    contentItem: Item {
        Icon { id: glyph; name: root.iconName; size: 18; tone: !root.enabled ? Theme.textFaint : root.danger ? Theme.bad : root.on ? Theme.accentHigh : Theme.textSoft; opacity: root.enabled ? 1 : 0.5; anchors { left: parent.left; leftMargin: 11; top: words.top; topMargin: 3 } }
        Column {
            id: words
            anchors { left: glyph.right; leftMargin: 11; right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
            AppText { width: parent.width; text: root.text; color: !root.enabled ? Theme.textFaint : root.danger ? Theme.bad : Theme.text }
            AppText { width: parent.width; visible: root.blockedReason !== ""; text: root.blockedReason; size: Theme.small; color: Theme.textFaint; wrapMode: Text.Wrap; elide: Text.ElideNone }
        }
    }
    background: Rectangle { radius: 9; color: root.highlighted || root.hovered ? Theme.fillHover : "transparent" }
}
