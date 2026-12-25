pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Templates as T
import "../theme"
import "../components"

GlassPanel {
    id: root
    radius: 26
    readonly property var items: [
        { key: "home", icon: "house" }, { key: "projects", icon: "folder-open" }, { key: "library", icon: "images" },
        { key: "processing", icon: "wand-sparkles" }, { key: "live", icon: "camcorder" }, { key: "exports", icon: "film" }, { key: "settings", icon: "settings" }]

    T.AbstractButton {                     // the logo leads to the program and its maker
        id: logo
        objectName: "nav_about"
        width: 66
        height: 66
        y: 16
        anchors.horizontalCenter: parent.horizontalCenter
        hoverEnabled: true
        focusPolicy: Qt.StrongFocus
        Accessible.name: "Zamineo, " + Store.s.nav_about
        Keys.onReturnPressed: click()
        onClicked: app.go("about")
        Image {
            anchors.fill: parent
            source: "image://brand/icon"
            sourceSize: Qt.size(264, 264)
            mipmap: true
            scale: logo.pressed ? 0.96 : logo.hovered ? 1.07 : 1
            Behavior on scale { NumberAnimation { duration: Theme.smooth; easing.type: Easing.OutBack } }
        }
        FocusRing { control: logo; around: 16 }
        HoverTip { text: Store.s.nav_about; active: logo.hovered || logo.visualFocus }
    }
    Item {
        anchors { top: logo.bottom; topMargin: 18; left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: 16 }
        Repeater {
            id: keys
            model: root.items.length
            T.AbstractButton {
                objectName: "nav_" + item.key
                id: key
                required property int index
                readonly property var item: root.items[index]
                readonly property bool on: Store.page === item.key
                readonly property bool last: index === root.items.length - 1
                width: 98
                height: 72
                anchors.horizontalCenter: parent.horizontalCenter
                y: last ? parent.height - height : index * 78
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                Accessible.name: caption.text
                Accessible.description: item.key === "live" && app.live.view.active === true ? Store.s.live_camera_on : ""
                Accessible.role: Accessible.PageTab
                Accessible.checked: on
                Keys.onReturnPressed: click()
                Keys.onUpPressed: if (index > 0) keys.itemAt(index - 1).forceActiveFocus(Qt.TabFocusReason)
                Keys.onDownPressed: if (!last) keys.itemAt(index + 1).forceActiveFocus(Qt.TabFocusReason)
                onClicked: app.go(item.key)
                Rectangle {
                    anchors.fill: parent
                    radius: 18
                    color: key.on ? Theme.fillHover : key.pressed ? Theme.fillPress : key.hovered ? Theme.fill : "transparent"
                    border.width: key.on ? 1 : 0
                    border.color: Theme.line
                    Behavior on color { ColorAnimation { duration: Theme.quick } }
                    FocusRing { control: key; around: 18 }
                }
                Icon {
                    name: key.item.icon
                    size: 23
                    stroke: "1.6"
                    y: 14
                    anchors.horizontalCenter: parent.horizontalCenter
                    tone: key.on ? Theme.accentHigh : key.hovered ? Theme.text : Theme.textSoft
                }
                Rectangle {                    // seen from every page: the camera is on
                    objectName: "camera_on"
                    visible: key.item.key === "live" && app.live.view.active === true
                    width: 9
                    height: 9
                    radius: 4.5
                    color: Theme.bad
                    x: parent.width / 2 + 13
                    y: 11
                }
                AppText {
                    id: caption
                    text: Store.s["nav_" + key.item.key]
                    size: Theme.small
                    font.weight: key.on ? Font.DemiBold : Font.Normal
                    color: key.on ? Theme.text : key.hovered ? Theme.text : Theme.textSoft
                    y: 43
                    width: parent.width + 8
                    x: -4
                    horizontalAlignment: Text.AlignHCenter
                }
            }
        }
    }
}
