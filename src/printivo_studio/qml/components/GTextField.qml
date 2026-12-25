import QtQuick
import QtQuick.Templates as T
import "../theme"

T.TextField {
    id: root
    property bool latin: false          // addresses, keys and numbers stay left to right
    property string iconName: ""
    property string suffix: ""
    readonly property bool flipped: Store.rtl && !latin
    readonly property real headRoom: iconName ? 42 : 14
    readonly property real tailRoom: suffix ? tail.implicitWidth + 24 : 14
    implicitHeight: 42
    implicitWidth: 220
    leftPadding: flipped ? tailRoom : headRoom
    rightPadding: flipped ? headRoom : tailRoom
    font.family: Theme.face(text + placeholderText, false)
    font.pixelSize: Theme.body
    color: Theme.text
    placeholderTextColor: Theme.textFaint
    selectionColor: Theme.accentDeep
    selectedTextColor: "#ffffff"
    verticalAlignment: TextInput.AlignVCenter
    horizontalAlignment: TextInput.AlignLeft
    LayoutMirroring.enabled: flipped
    selectByMouse: true
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: placeholderText
    background: Rectangle {
        radius: Theme.r2
        color: Theme.sink(0.28)
        border.width: root.activeFocus ? 2 : 1
        border.color: root.activeFocus ? Theme.accent : root.hovered ? Theme.lineStrong : Theme.line
    }
    Icon { visible: root.iconName !== ""; name: root.iconName; size: 18; tone: Theme.textFaint; y: (root.height - 18) / 2; x: root.flipped ? root.width - 32 : 14 }
    AppText { id: tail; visible: root.suffix !== ""; text: root.suffix; color: Theme.textFaint; y: (root.height - height) / 2; x: root.flipped ? 14 : root.width - 14 - width }
    Text {
        visible: root.text === "" && root.preeditText === ""
        text: root.placeholderText
        font: root.font
        color: Theme.textFaint
        elide: Text.ElideRight
        x: root.leftPadding
        width: root.width - root.leftPadding - root.rightPadding
        height: root.height
        verticalAlignment: Text.AlignVCenter
        horizontalAlignment: root.flipped ? Text.AlignRight : Text.AlignLeft
        LayoutMirroring.enabled: false
    }
}
