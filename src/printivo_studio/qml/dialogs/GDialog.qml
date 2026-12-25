import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import "../theme"
import "../components"

// A sheet of glass over the softened page.
T.Popup {
    id: root
    property string title: ""
    property string iconName: ""
    property color iconTone: Theme.accentHigh
    property bool closable: true
    default property alias body: holder.data
    property alias actions: feet.data
    parent: T.Overlay.overlay
    anchors.centerIn: parent
    width: 480
    height: Math.min(implicitHeight, parent ? parent.height - 60 : implicitHeight)
    implicitHeight: sheet.implicitHeight + topPadding + bottomPadding
    padding: 28
    modal: true
    focus: true
    closePolicy: closable ? T.Popup.CloseOnEscape : T.Popup.NoAutoClose
    T.Overlay.modal: Item {}
    onAboutToShow: Ui.dialogs += 1
    onAboutToHide: Ui.dialogs = Math.max(0, Ui.dialogs - 1)

    background: GlassPanel {
        radius: 26
        src: Ui.sceneBlur || Ui.roomBlur
        tint: Theme.sheet
        edge: 0.17
    }
    contentItem: Item {
        implicitHeight: sheet.implicitHeight
        LayoutMirroring.enabled: Store.rtl
        LayoutMirroring.childrenInherit: true
        ColumnLayout {
            id: sheet
            anchors { left: parent.left; right: parent.right; top: parent.top }
            spacing: 18
            RowLayout {
                Layout.fillWidth: true
                spacing: 13
                Rectangle {
                    visible: root.iconName !== ""
                    implicitWidth: 42
                    implicitHeight: 42
                    radius: 13
                    color: Qt.rgba(root.iconTone.r, root.iconTone.g, root.iconTone.b, 0.13)
                    Icon { anchors.centerIn: parent; name: root.iconName; size: 21; tone: root.iconTone }
                }
                AppText { text: root.title; size: 20; large: true; strong: true; Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 2 }
                GIconButton { objectName: "dialog_close"; visible: root.closable; Layout.alignment: Qt.AlignTop; iconName: "x"; tip: Store.s.close; tone: Theme.textSoft; onTriggered: root.close() }
            }
            ColumnLayout { id: holder; Layout.fillWidth: true; spacing: 14 }
            RowLayout {
                id: feet
                Layout.fillWidth: true
                Layout.topMargin: 6
                spacing: 10
            }
        }
    }
    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.smooth; easing.type: Easing.OutCubic }
        NumberAnimation { property: "scale"; from: 0.97; to: 1; duration: Theme.smooth; easing.type: Easing.OutCubic }
    }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.quick } }
}
