import QtQuick
import QtQuick.Templates as T
import "../theme"

// The only tooltip of the window; HoverTip moves it from control to control.
T.ToolTip {
    id: root
    property Item target: null
    parent: target
    y: -implicitHeight - 9
    x: parent ? (parent.width - implicitWidth) / 2 : 0
    implicitWidth: Math.min(330, label.implicitWidth + 26)
    implicitHeight: label.implicitHeight + 18
    margins: 10
    delay: 0
    timeout: 9000
    closePolicy: T.Popup.CloseOnEscape
    contentItem: AppText {
        id: label
        text: root.text
        size: Theme.small
        wrapMode: Text.Wrap
        elide: Text.ElideNone
        LayoutMirroring.enabled: Store.rtl
        leftPadding: 13; rightPadding: 13
    }
    background: Rectangle { radius: 10; color: Theme.raised; border.width: 1; border.color: Theme.lineStrong }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.quick } }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 90 } }
    Connections {
        target: Ui
        function onTip(item, text) { root.target = item; root.text = text; root.open() }
        function onUntip(item) { if (root.target === item) root.close() }
    }
}
