import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

ColumnLayout {
    property string title: ""
    property string text: ""
    Layout.fillWidth: true
    spacing: 6
    AppText { Layout.fillWidth: true; text: parent.title; size: Theme.heading; strong: true; wrapMode: Text.Wrap; elide: Text.ElideNone }
    AppText { visible: text !== ""; Layout.fillWidth: true; text: parent.text; color: Theme.textSoft; wrapMode: Text.Wrap; elide: Text.ElideNone }
}
