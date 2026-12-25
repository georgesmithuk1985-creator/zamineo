import QtQuick
import QtQuick.Layouts
import "../theme"

// The empty studio. Drop a video into the camera frame, or press the button.
Item {
    id: root
    property bool centred: false            // import step: everything in the middle
    property string title: Store.s.hero_title
    property string text: Store.s.hero_text
    readonly property bool waiting: drop.containsDrag

    DropArea {
        id: drop
        anchors.fill: parent
        keys: ["text/uri-list"]
        onDropped: event => {
            const url = event.urls.find(u => /\.(mov|mp4|m4v|mkv|avi|webm)$/i.test(String(u)))
            if (!url) { Ui.say("warning", Store.s.not_a_video); return }
            event.accept()
            app.importVideo(url)
            app.go("processing")
        }
    }
    ShaderEffect {
        anchors.fill: parent
        property real radius: 28
        property real lit: root.waiting ? 1 : 0
        property real cx: root.centred ? 0.5 : Store.rtl ? 0.29 : 0.71
        property color ray: Theme.ray
        property color wall: Theme.wallTop
        property color ground: Theme.wallLow
        property real bright: Theme.light ? 1 : 0
        readonly property size size: Qt.size(width, height)
        fragmentShader: "../shaders/stage.frag.qsb"
        Behavior on lit { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
    }

    // viewfinder
    Item {
        id: finder
        width: root.centred ? Math.min(440, root.width * 0.55) : Math.min(420, root.width * 0.36)
        height: width * 9 / 16
        anchors.verticalCenter: parent.verticalCenter
        anchors.verticalCenterOffset: root.centred ? -78 : -6
        x: root.centred ? (root.width - width) / 2 : root.width * (Store.rtl ? 0.29 : 0.71) - width / 2
        scale: root.waiting ? 0.965 : 1
        LayoutMirroring.enabled: false
        Behavior on scale { NumberAnimation { duration: Theme.smooth; easing.type: Easing.OutBack } }
        Repeater {
            model: 4
            Item {
                required property int index
                readonly property bool east: index % 2 === 1
                readonly property bool low: index > 1
                width: 30
                height: 30
                x: east ? finder.width - width : 0
                y: low ? finder.height - height : 0
                clip: true
                Rectangle {
                    width: 60; height: 60; radius: 14
                    x: parent.east ? -30 : 0
                    y: parent.low ? -30 : 0
                    color: "transparent"
                    border.width: 2
                    border.color: root.waiting ? Theme.accentHigh : Theme.veil(0.55)
                    Behavior on border.color { ColorAnimation { duration: Theme.smooth } }
                }
            }
        }
        Column {
            anchors.centerIn: parent
            spacing: 12
            Icon { name: "file-video"; size: 46; stroke: "1.1"; tone: root.waiting ? Theme.accentHigh : Theme.text; anchors.horizontalCenter: parent.horizontalCenter }
            AppText { text: root.waiting ? Store.s.drop_now : Store.s.drop_here; size: Theme.strong; color: root.waiting ? Theme.accentHigh : Theme.text; horizontalAlignment: Text.AlignHCenter; anchors.horizontalCenter: parent.horizontalCenter }
        }
    }

    ColumnLayout {
        spacing: 0
        width: root.centred ? Math.min(560, root.width - 60) : Math.min(470, root.width * 0.42)
        anchors.horizontalCenter: root.centred ? parent.horizontalCenter : undefined
        anchors.left: root.centred ? undefined : parent.left
        anchors.leftMargin: 52
        anchors.verticalCenter: root.centred ? undefined : parent.verticalCenter
        y: root.centred ? finder.y + finder.height + 34 : 0
        AppText {
            Layout.fillWidth: true
            text: root.title
            size: root.centred ? 26 : Theme.hero
            large: true
            font.weight: Font.Bold
            wrapMode: Text.Wrap
            elide: Text.ElideNone
            lineHeight: Store.fa ? 1.05 : 1.08
            horizontalAlignment: root.centred ? Text.AlignHCenter : Text.AlignLeft
        }
        AppText {
            Layout.fillWidth: true
            Layout.topMargin: root.centred ? 8 : 14
            text: root.text
            size: Theme.strong
            color: Theme.textSoft
            wrapMode: Text.Wrap
            elide: Text.ElideNone
            horizontalAlignment: root.centred ? Text.AlignHCenter : Text.AlignLeft
        }
        GButton {
            objectName: "home_import"
            Layout.topMargin: root.centred ? 20 : 28
            Layout.alignment: root.centred ? Qt.AlignHCenter : Qt.AlignLeft
            kind: "primary"
            tall: 52
            text: Store.s.pick_video
            iconName: "folder-open"
            onTriggered: Ui.pickVideo()
        }
    }
}
