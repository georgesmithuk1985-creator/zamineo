pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import "../theme"

// Measured facts of a finished file. Problems come first, the rest unfolds on request.
ColumnLayout {
    id: root
    property var checks: []
    property int columns: 3
    property int limit: 6
    property bool all: false
    readonly property var sorted: checks.filter(c => !c.ok).concat(checks.filter(c => c.ok))
    readonly property int shown: all ? sorted.length : Math.min(sorted.length, Math.max(limit, checks.filter(c => !c.ok).length))
    spacing: 8

    GridLayout {
        Layout.fillWidth: true
        columns: root.columns
        columnSpacing: 26
        rowSpacing: 11
        Repeater {
            model: root.shown
            RowLayout {
                id: line
                required property int index
                readonly property var c: root.sorted[index] || ({})
                Layout.fillWidth: true
                Layout.preferredWidth: 10
                Layout.alignment: Qt.AlignTop
                spacing: 10
                Icon { name: line.c.ok ? "circle-check" : "circle-x"; size: 18; tone: line.c.ok ? Theme.good : Theme.bad; Layout.alignment: Qt.AlignTop; Layout.topMargin: 2 }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    AppText { Layout.fillWidth: true; text: Fmt.t(line.c.name); size: Theme.small; color: Theme.textSoft; wrapMode: Text.Wrap; elide: Text.ElideNone }
                    AppText { id: value; Layout.fillWidth: true; text: Fmt.t(line.c.value); size: Theme.small; font.weight: Font.Medium; color: line.c.ok ? Theme.text : Theme.bad; wrapMode: Text.Wrap; maximumLineCount: 2
                        HoverHandler { id: over }
                        HoverTip { text: (value.truncated ? Fmt.t(line.c.value) + "\n" : "") + (line.c.expected ? Fmt.f(Store.s.check_expected, { n: line.c.expected }) : ""); active: over.hovered }
                    }
                }
            }
        }
    }
    GButton {
        objectName: root.objectName + "_all"
        visible: root.sorted.length > root.limit
        kind: "quiet"
        tall: 32
        font.pixelSize: Theme.small
        Layout.leftMargin: -12
        iconName: root.all ? "chevron-up" : "chevron-down"
        text: root.all ? Store.s.fewer_checks : Fmt.f(Store.s.all_checks, { n: root.sorted.length })
        onTriggered: root.all = !root.all
    }
}
