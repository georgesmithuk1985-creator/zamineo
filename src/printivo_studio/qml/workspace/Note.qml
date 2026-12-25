import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// A quiet remark with an icon.
RowLayout {
    id: root
    property string text: ""
    property string iconName: "info"
    property color tone: Theme.textFaint
    Layout.fillWidth: true
    spacing: 9
    visible: text !== ""
    Icon { name: root.iconName; size: 16; tone: root.tone; Layout.alignment: Qt.AlignTop; Layout.topMargin: 2 }
    AppText { Layout.fillWidth: true; text: root.text; size: Theme.small; color: root.tone === Theme.textFaint ? Theme.textSoft : root.tone; wrapMode: Text.Wrap; elide: Text.ElideNone }
}
