import QtQuick
import QtQuick.Window
import QtQuick.Effects
import QtQuick.Dialogs
import QtQuick.Templates as T
import "theme"
import "components"
import "dialogs"
import "pages"

T.ApplicationWindow {
    id: win
    width: 1440
    height: 900
    minimumWidth: 1180
    minimumHeight: 720
    visible: true
    title: Store.s.app_name
    color: Theme.ink
    font.family: Theme.family
    font.pixelSize: Theme.body
    LayoutMirroring.enabled: Store.rtl
    LayoutMirroring.childrenInherit: true
    property bool leaving: false
    function frame() { Application.styleHints.colorScheme = Theme.light ? Qt.ColorScheme.Light : Qt.ColorScheme.Dark; brand.paint(win, Theme.hex(Theme.ink), Theme.light) }      // title bar and Windows dialogs
    Connections { target: Theme; function onKeyChanged() { win.frame() } }
    onClosing: close => {                     // a recording or a broadcast never ends by accident
        if (leaving || !app.live.view.sending) return
        close.accepted = false
        Ui.confirm({ title: Store.s.live_close_title, text: Store.s.live_close_text, icon: "camcorder", accept: Store.s.live_close_yes, danger: true, run: () => { win.leaving = true; win.close() } })
    }

    // ---- scene: everything a dialog may blur ----
    Item {
        id: scene
        anchors.fill: parent

        ShaderEffect {
            id: room
            anchors.fill: parent
            layer.enabled: true
            property real mirror: Store.rtl ? 1 : 0
            property real soft: 0
            property real dpr: Screen.devicePixelRatio
            property color wallTop: Theme.wallTop
            property color wallLow: Theme.wallLow
            property color glow: Theme.glow
            property real bright: Theme.light ? 1 : 0
            readonly property size res: Qt.size(width, height)
            fragmentShader: "shaders/backdrop.frag.qsb"
        }

        Rail {
            id: rail
            anchors { left: parent.left; top: parent.top; bottom: parent.bottom; margins: Theme.margin }
            width: 116
        }
        TopBar {
            id: bar
            anchors { left: rail.right; right: parent.right; top: parent.top; leftMargin: 26; rightMargin: 26 }
            height: 76
        }
        Loader {
            id: pages
            property string shown: ""
            anchors { left: bar.left; right: bar.right; top: bar.bottom; bottom: parent.bottom }
            source: ({ home: "pages/HomePage.qml", projects: "pages/ProjectsPage.qml", library: "pages/LibraryPage.qml",
                       processing: "pages/ProcessingPage.qml", live: "pages/LivePage.qml", exports: "pages/ExportsPage.qml", settings: "pages/SettingsPage.qml", about: "pages/AboutPage.qml" })[Store.page] || "pages/HomePage.qml"
            onLoaded: { Ui.immersive = false; arrive.restart() }
            ParallelAnimation {
                id: arrive
                NumberAnimation { target: pages; property: "opacity"; from: 0; to: 1; duration: Theme.smooth; easing.type: Easing.OutCubic }
                NumberAnimation { target: glide; property: "y"; from: 6; to: 0; duration: Theme.smooth; easing.type: Easing.OutCubic }
            }
            transform: Translate { id: glide }
        }
    }

    // every page is read and prepared beside the window, so its first visit is as quick as the next one
    Timer {
        property var kept: []
        interval: 500
        running: win.visible
        onTriggered: kept = ["Projects", "Library", "Processing", "Live", "Exports", "Settings", "About"].map(n => Qt.createComponent("pages/" + n + "Page.qml", Component.Asynchronous))
    }

    // the room out of focus, sampled by every glass panel
    ShaderEffect {
        id: softRoom
        visible: false
        width: 360
        height: Math.max(1, Math.round(360 * win.height / Math.max(1, win.width)))
        property real mirror: Store.rtl ? 1 : 0
        property real soft: 1
        property real dpr: 1
        property color wallTop: Theme.wallTop
        property color wallLow: Theme.wallLow
        property color glow: Theme.glow
        property real bright: Theme.light ? 1 : 0
        readonly property size res: Qt.size(win.width, win.height)
        fragmentShader: "shaders/backdrop.frag.qsb"
    }
    ShaderEffectSource { id: roomBlur; visible: false; sourceItem: softRoom; smooth: true; width: softRoom.width; height: softRoom.height }

    // the page out of focus, taken once when a dialog opens
    ShaderEffectSource {
        id: sceneShot
        visible: false
        sourceItem: Ui.dialogs > 0 || veil.opacity > 0 ? scene : null
        live: false
        width: win.width
        height: win.height
        textureSize: Qt.size(Math.max(1, win.width / 3), Math.max(1, win.height / 3))
    }
    Item {
        id: veil
        anchors.fill: parent
        opacity: Ui.dialogs > 0 ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Theme.smooth } }
        MultiEffect {
            id: sceneBlur
            anchors.fill: parent
            source: sceneShot
            autoPaddingEnabled: false
            blurEnabled: true
            blur: 1
            blurMax: 64
            brightness: -0.10
            saturation: -0.15
        }
        Rectangle { anchors.fill: parent; color: Qt.rgba(0.02, 0.02, 0.025, Theme.light ? 0.30 : 0.46) }
    }

    ShaderEffectSource { id: sceneSoft; visible: false; sourceItem: veil.visible ? sceneBlur : null; width: win.width / 4; height: win.height / 4; textureSize: Qt.size(Math.max(1, win.width / 4), Math.max(1, win.height / 4)) }

    // the viewer in full-screen
    Rectangle {
        id: stage
        anchors.fill: parent
        visible: Ui.immersive
        color: Theme.light ? Theme.ink : "#000000"
    }
    Connections {
        target: Ui
        property int before: Window.Windowed
        function onImmersiveChanged() {
            if (Ui.immersive) { before = win.visibility; win.visibility = Window.FullScreen }
            else if (win.visibility === Window.FullScreen) win.visibility = before === Window.FullScreen ? Window.Windowed : before
        }
        function onDialogsChanged() { if (Ui.dialogs === 1) sceneShot.scheduleUpdate() }
    }
    Shortcut { sequences: ["Escape"]; enabled: Ui.immersive; onActivated: Ui.immersive = false }

    DialogHost { anchors.fill: parent }
    Toasts { anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: Store.page === "processing" ? 106 : 26 } }
    TipBubble {}

    // ---- native file pickers ----
    FileDialog {
        id: videoPicker
        title: Store.s.pick_video
        nameFilters: [Store.s.filter_videos + " (*.mov *.mp4 *.m4v *.mkv *.avi *.webm)", Store.s.filter_all + " (*)"]
        onAccepted: { app.importVideo(selectedFile); app.go("processing") }
    }
    FileDialog {
        id: relinkPicker
        title: Store.s.relink
        nameFilters: videoPicker.nameFilters
        onAccepted: app.relinkSource(selectedFile)
    }
    FileDialog {
        id: studioPicker
        property string category: ""
        title: Store.s.import_studios
        fileMode: FileDialog.OpenFiles
        nameFilters: [Store.s.filter_studios + " (*.jpg *.jpeg *.png *.webp *.tif *.tiff *.bmp *.mp4 *.mov *.m4v *.mkv)", Store.s.filter_all + " (*)"]
        onAccepted: app.importBackgrounds(selectedFiles, category)
    }
    Connections {
        target: Ui
        function onPickVideo() { videoPicker.open() }
        function onRelink() { relinkPicker.open() }
        function onPickStudios(category) { studioPicker.category = category; studioPicker.open() }
    }

    Component.onCompleted: {
        frame()
        Ui.roomBlur = roomBlur
        Ui.sceneBlur = sceneSoft
        Ui.stage = stage
    }
}
