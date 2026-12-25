pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// The program and its maker, with an invitation to the channel, the Instagram page and the mailbox.
Item {
    id: page
    readonly property var maker: app.maker

    component Way: GlassPanel {
        id: way
        property string kind: ""
        property string glyph: ""
        property string action: ""
        property string tool: "external-link"
        property var colours: [Theme.accent, Theme.accentDeep]
        Layout.fillWidth: true
        Layout.fillHeight: true
        implicitHeight: 40 + inside.implicitHeight
        Layout.preferredWidth: 100
        radius: 22
        HoverHandler { id: over }
        transform: Translate { y: over.hovered ? -5 : 0; Behavior on y { NumberAnimation { duration: Theme.smooth; easing.type: Easing.OutCubic } } }
        ColumnLayout {
            id: inside
            anchors { fill: parent; margins: 22; bottomMargin: 18 }
            spacing: 0
            RowLayout {
                Layout.fillWidth: true
                spacing: 14
                Rectangle {
                    implicitWidth: 52
                    implicitHeight: 52
                    radius: 16
                    scale: over.hovered ? 1.06 : 1
                    Behavior on scale { NumberAnimation { duration: Theme.smooth; easing.type: Easing.OutBack } }
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: way.colours[0] }
                        GradientStop { position: 1; color: way.colours[1] }
                    }
                    Icon { anchors.centerIn: parent; name: way.glyph; size: 27; tone: "#ffffff"; stroke: "1.9" }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    AppText { Layout.fillWidth: true; text: Store.s["about_" + way.kind]; size: Theme.heading; strong: true }
                    AppText { Layout.fillWidth: true; text: Fmt.ltr(page.maker[way.kind]); color: Theme.accentHigh; size: Theme.small; font.weight: Font.Medium; elide: Text.ElideMiddle }
                }
            }
            AppText { Layout.fillWidth: true; Layout.fillHeight: true; Layout.topMargin: 14; Layout.bottomMargin: 16; verticalAlignment: Text.AlignTop; text: Store.s["about_" + way.kind + "_text"]; color: Theme.textSoft; wrapMode: Text.Wrap; elide: Text.ElideNone }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                GButton { objectName: "about_" + way.kind; Layout.fillWidth: true; tall: 42; kind: way.kind === "youtube" ? "primary" : "glass"; iconName: way.tool; text: way.action; onTriggered: app.contact(way.kind) }
                GIconButton { objectName: "about_" + way.kind + "_copy"; side: 42; iconName: "copy"; tone: Theme.textSoft; tip: Store.s.about_copy; onTriggered: app.copyContact(way.kind) }
            }
        }
    }

    PageScroll {
        anchors.fill: parent
        anchors.rightMargin: -18
        gutter: 18
        bottomSpace: 20
        ColumnLayout {
            width: parent.width
            spacing: 24

            Item {
                Layout.fillWidth: true
                id: hero
                Layout.preferredHeight: Math.max(344, words.implicitHeight + 64, Math.min(470, page.height - 300))
                ShaderEffect {
                    anchors.fill: parent
                    property real radius: 28
                    property real lit: 0.35
                    property real cx: Store.rtl ? 0.80 : 0.20
                    property color ray: Theme.ray
                    property color wall: Theme.wallTop
                    property color ground: Theme.wallLow
                    property real bright: Theme.light ? 1 : 0
                    readonly property size size: Qt.size(width, height)
                    fragmentShader: "../shaders/stage.frag.qsb"
                }
                ColumnLayout {
                    id: mark
                    width: parent.width * 0.36
                    anchors { left: parent.left; leftMargin: 20; verticalCenter: parent.verticalCenter }
                    spacing: 6
                    Image {
                        id: logo
                        Layout.alignment: Qt.AlignHCenter
                        readonly property real side: Math.min(250, hero.height * 0.52)
                        Layout.preferredWidth: side
                        Layout.preferredHeight: side
                        source: "image://brand/icon"
                        sourceSize: Qt.size(640, 640)
                        mipmap: true
                        Accessible.name: "Zamineo"
                        transform: Translate { id: float }
                        SequentialAnimation {
                            running: page.visible
                            loops: Animation.Infinite
                            NumberAnimation { target: float; property: "y"; from: 0; to: -7; duration: 2200; easing.type: Easing.InOutSine }
                            NumberAnimation { target: float; property: "y"; to: 0; duration: 2200; easing.type: Easing.InOutSine }
                        }
                    }
                    Text { Layout.alignment: Qt.AlignHCenter; textFormat: Text.StyledText; text: 'zamine<font color="#' + Theme.hex(Theme.accent) + '">o</font>'; color: Theme.text; font { family: "Vazirmatn"; pixelSize: 40; weight: Font.Bold; letterSpacing: -0.6 } }
                    AppText { Layout.fillWidth: true; text: Fmt.f(Store.s.version, { n: Store.system.version }); color: Theme.textFaint; size: Theme.small; horizontalAlignment: Text.AlignHCenter }
                }
                ColumnLayout {
                    id: words
                    anchors { left: mark.right; leftMargin: 26; right: parent.right; rightMargin: 48; verticalCenter: parent.verticalCenter }
                    spacing: 0
                    AppText { Layout.fillWidth: true; text: Store.s.about_maker; color: Theme.accentHigh; font.weight: Font.Medium; size: Theme.strong }
                    AppText { Layout.fillWidth: true; Layout.topMargin: 2; text: page.maker.name; size: 40; large: true; font.weight: Font.Bold }
                    AppText { Layout.fillWidth: true; Layout.topMargin: 12; text: Store.s.about_bio; size: 16; color: Theme.textSoft; wrapMode: Text.Wrap; elide: Text.ElideNone }
                    AppText { Layout.fillWidth: true; Layout.topMargin: 14; text: Store.s.about_invite; size: Theme.heading; strong: true; wrapMode: Text.Wrap; elide: Text.ElideNone }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 6
                spacing: 20
                Way { kind: "youtube"; glyph: "youtube"; colours: ["#ff4b3e", "#d9102f"]; action: Store.s.about_youtube_go }
                Way { kind: "instagram"; glyph: "instagram"; colours: ["#f58a2c", "#b32fb8"]; action: Store.s.about_instagram_go }
                Way { kind: "email"; glyph: "mail"; tool: "pencil"; colours: ["#6a5cff", "#1f9be0"]; action: Store.s.about_email_go }
            }
        }
    }
}
