import QtQuick
import QtQuick.Effects
import QtQuick.Window

// The first thing on the screen: the logo builds itself, then the name of the program and of its maker.
// It stays for `rest` milliseconds and until the program behind it is ready. A click or a key does not wait for the rest.
Window {
    id: win
    property string label: ""
    property string maker: ""
    property string version: ""
    property string family: "Vazirmatn"
    property int rest: 2900
    property bool ready: false           // set by app.py when the window of the program exists
    property bool intro: true            // the logo still moves
    property bool rested: false
    property bool skip: false
    property bool over: false
    signal finished()
    function check() { if (ready && !intro && (rested || skip) && !over) { over = true; finished() } }
    function leave() { goodbye.start() }
    onReadyChanged: check()
    onIntroChanged: check()
    onRestedChanged: check()
    onSkipChanged: { if (skip && intro) opening.complete(); check() }

    readonly property real unit: Math.min(1, Screen.width / 1100, Screen.height / 760)
    width: Math.round(920 * unit)
    height: Math.round(640 * unit)
    x: Screen.virtualX + Math.round((Screen.width - width) / 2)
    y: Screen.virtualY + Math.round((Screen.height - height) / 2)
    flags: Qt.SplashScreen | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint
    color: "transparent"
    title: "Zamineo – George Smith"
    visible: true
    onClosing: skip = true                // Alt+F4 only closes the start screen

    Item {
        id: all
        width: 920
        height: 640
        scale: win.unit
        transformOrigin: Item.TopLeft
        opacity: 0
        focus: true
        Keys.onPressed: win.skip = true

        RectangularShadow { anchors.fill: card; radius: 40; offset.y: 14; blur: 30; spread: -4; color: Qt.rgba(0, 0, 0, 0.5) }
        ShaderEffect {
            id: card
            x: 30
            y: 24
            width: 860
            height: 580
            property real radius: 40
            property real lit: 0
            property real cx: 0.5
            property color ray: "#38248a"
            property color wall: "#17132e"
            property color ground: "#0b0a1a"
            property real bright: 0
            readonly property size size: Qt.size(width, height)
            fragmentShader: "shaders/stage.frag.qsb"
        }

        // the logo in its four parts; the picture is larger than the visible Z, so it reaches out of its box
        component Part: Image {
            property string part: ""
            source: "image://brand/" + part
            width: 400
            height: 400
            sourceSize: Qt.size(Math.ceil(400 * win.unit * Screen.devicePixelRatio), Math.ceil(400 * win.unit * Screen.devicePixelRatio))
            smooth: true
        }
        Item {
            id: logo
            width: 400
            height: 400
            x: (920 - width) / 2
            y: 8
            Item {                       // the paper comes down from its roll
                id: paper
                property real down: 0
                y: 100
                width: 400
                height: 205 * down
                clip: true
                Part { part: "sheet"; y: -100 }
            }
            Item {                       // and runs out over the floor
                id: run
                property real out: 0
                x: 70
                width: 260 * out
                height: 400
                clip: true
                Part { part: "floor"; x: -70 }
            }
            Part { id: roll; part: "roll"; opacity: 0; y: -46 }
            Part { id: person; part: "person"; opacity: 0; y: 44 }
        }
        Text {
            id: word
            property real rise: 22
            anchors.horizontalCenter: card.horizontalCenter
            y: 338 + rise
            opacity: 0
            textFormat: Text.StyledText
            text: 'zamine<font color="#9b8bff">o</font>'
            color: "#ffffff"
            font { family: win.family; pixelSize: 84; weight: Font.Bold; letterSpacing: -1.5 }
        }
        Column {
            id: credit
            property real rise: 14
            anchors.horizontalCenter: card.horizontalCenter
            y: 474 + rise
            opacity: 0
            spacing: 0
            Text { anchors.horizontalCenter: parent.horizontalCenter; text: win.label; color: "#bdb8d6"; font { family: win.family; pixelSize: 18 } }
            Text { anchors.horizontalCenter: parent.horizontalCenter; text: win.maker; color: "#ffffff"; font { family: win.family; pixelSize: 32; weight: Font.DemiBold } }
        }
        Text { text: win.version; color: "#8d88a8"; opacity: credit.opacity; font { family: win.family; pixelSize: 13 } anchors { right: card.right; bottom: card.bottom; rightMargin: 30; bottomMargin: 20 } }
        MouseArea { anchors.fill: card; onClicked: win.skip = true }
    }

    SequentialAnimation {
        id: opening
        running: true
        ParallelAnimation {
            NumberAnimation { target: all; property: "opacity"; to: 1; duration: 320 }
            NumberAnimation { target: card; property: "lit"; to: 0.85; duration: 1700; easing.type: Easing.OutCubic }
            SequentialAnimation {
                PauseAnimation { duration: 260 }
                ParallelAnimation {
                    NumberAnimation { target: roll; property: "y"; to: 0; duration: 430; easing.type: Easing.OutBack }
                    NumberAnimation { target: roll; property: "opacity"; to: 1; duration: 240 }
                }
                NumberAnimation { target: paper; property: "down"; to: 1; duration: 520; easing.type: Easing.InOutCubic }
                NumberAnimation { target: run; property: "out"; to: 1; duration: 340; easing.type: Easing.OutCubic }
                ParallelAnimation {
                    NumberAnimation { target: person; property: "y"; to: 0; duration: 460; easing.type: Easing.OutBack }
                    NumberAnimation { target: person; property: "opacity"; to: 1; duration: 220 }
                    SequentialAnimation {
                        PauseAnimation { duration: 180 }
                        ParallelAnimation {
                            NumberAnimation { target: word; property: "rise"; to: 0; duration: 420; easing.type: Easing.OutCubic }
                            NumberAnimation { target: word; property: "opacity"; to: 1; duration: 360 }
                        }
                    }
                    SequentialAnimation {
                        PauseAnimation { duration: 470 }
                        ParallelAnimation {
                            NumberAnimation { target: credit; property: "rise"; to: 0; duration: 420; easing.type: Easing.OutCubic }
                            NumberAnimation { target: credit; property: "opacity"; to: 1; duration: 380 }
                        }
                    }
                }
            }
        }
        onFinished: win.intro = false
    }
    Timer { running: true; interval: win.rest; onTriggered: win.rested = true }
    SequentialAnimation {
        id: goodbye
        NumberAnimation { target: all; property: "opacity"; to: 0; duration: 300; easing.type: Easing.InCubic }
        ScriptAction { script: win.close() }
    }
}
