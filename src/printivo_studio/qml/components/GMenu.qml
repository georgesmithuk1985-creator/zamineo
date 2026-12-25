import QtQuick
import QtQuick.Templates as T
import "../theme"

T.Menu {
    id: root
    implicitWidth: 224
    implicitHeight: contentHeight + topPadding + bottomPadding
    padding: 6
    margins: 10
    delegate: GMenuItem {}
    contentItem: ListView {
        implicitHeight: contentHeight
        model: root.contentModel
        currentIndex: root.currentIndex
        interactive: false
        LayoutMirroring.enabled: Store.rtl
        LayoutMirroring.childrenInherit: true
    }
    background: Rectangle { implicitWidth: 224; radius: 14; color: Theme.raised; border.width: 1; border.color: Theme.lineStrong }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.quick } }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.quick } }
}
