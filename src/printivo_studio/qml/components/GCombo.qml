pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Templates as T
import "../theme"

// options: [{key, label}]
T.ComboBox {
    id: root
    property var options: []
    property var current
    property string name: ""
    signal picked(var key)
    model: options
    textRole: "label"
    valueRole: "key"
    currentIndex: Math.max(0, options.findIndex(o => o.key === current))
    displayText: options[currentIndex] ? options[currentIndex].label : ""
    implicitWidth: 220
    implicitHeight: 42
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: name
    onActivated: index => picked(options[index].key)
    contentItem: AppText { text: root.displayText; leftPadding: root.mirrored ? 38 : 14; rightPadding: root.mirrored ? 14 : 38 }
    indicator: Icon { name: "chevron-down"; size: 18; tone: Theme.textSoft; x: root.mirrored ? 12 : root.width - 30; y: (root.height - 18) / 2 }
    background: Rectangle {
        radius: Theme.r2
        color: root.pressed ? Theme.fillPress : root.hovered ? Theme.fillHover : Theme.fill
        border.width: 1
        border.color: Theme.line
        FocusRing { control: root }
    }
    delegate: T.ItemDelegate {
        id: line
        required property int index
        objectName: root.objectName + "_" + (root.options[index] ? root.options[index].key : index)
        width: ListView.view ? ListView.view.width : root.width
        height: 40
        hoverEnabled: true
        highlighted: root.highlightedIndex === index
        contentItem: AppText { text: root.options[line.index] ? root.options[line.index].label : ""; leftPadding: 12; rightPadding: 12; color: line.index === root.currentIndex ? Theme.accentHigh : Theme.text }
        background: Rectangle { radius: 9; color: line.highlighted || line.hovered ? Theme.fillHover : "transparent" }
    }
    popup: T.Popup {
        y: root.height + 6
        width: root.width
        height: Math.min(list.contentHeight + 12, 320)
        padding: 6
        margins: 10
        contentItem: ListView {
            id: list
            clip: true
            model: root.delegateModel
            currentIndex: root.highlightedIndex
            LayoutMirroring.enabled: Store.rtl
            LayoutMirroring.childrenInherit: true
            T.ScrollBar.vertical: GScrollBar {}
        }
        background: Rectangle { radius: 14; color: Theme.raised; border.width: 1; border.color: Theme.lineStrong }
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.quick } }
        exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.quick } }
    }
}
