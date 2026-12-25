import QtQuick
import QtQuick.Layouts
import "../theme"

// One labelled look value. Sends app.setLook while dragging (max. 12 times a second), double click restores the default.
ColumnLayout {
    id: root
    property string key: ""
    property string label: ""
    property string tip: ""
    property real from: 0
    property real to: 1
    property real factor: 1
    property bool bipolar: from < 0
    property bool physical: false      // stands for left and right in the picture, so it never mirrors
    readonly property real standard: Store.lookDefault(key)
    readonly property bool changed: Math.abs(slider.value - standard) > 0.004
    spacing: 0

    function reset() { slider.value = standard; Ui.lookTouched(); app.setLook(key, standard) }

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: 22
        spacing: 6
        AppText {
            text: root.label
            color: Theme.textSoft
            Layout.fillWidth: true
            HoverHandler { id: over }
            HoverTip { text: root.tip; active: over.hovered }
        }
        GIconButton {
            objectName: "look_" + root.key + "_reset"
            visible: root.changed
            side: 22; glyph: 13
            iconName: "rotate-ccw"
            tip: Store.s.reset_value
            tone: Theme.textSoft
            onTriggered: root.reset()
        }
        AppText {
            text: root.bipolar ? Fmt.signed(slider.value * root.factor) : Fmt.n(slider.value * 100 * root.factor)
            color: root.changed ? Theme.accentHigh : Theme.textSoft
            font.weight: Font.Medium
        }
    }
    GSlider {
        objectName: "look_" + root.key
        id: slider
        LayoutMirroring.enabled: Store.rtl && !root.physical
        Layout.fillWidth: true
        name: root.label
        from: root.from
        to: root.to
        stepSize: 0.01
        bipolar: root.bipolar
        value: Store.lookValue(root.key)
        onMoved: { Ui.lookTouched(); if (!slow.running) { app.setLook(root.key, value); slow.start() } else slow.pending = true }
        onPressedChanged: if (!pressed) app.setLook(root.key, value)
        TapHandler { onDoubleTapped: root.reset() }
        Connections {       // follow resets and undo that come from the controller
            target: Store
            function onLookChanged() { if (!slider.pressed) slider.value = Store.lookValue(root.key) }
        }
        Timer { id: slow; property bool pending: false; interval: 80; onTriggered: if (pending) { pending = false; app.setLook(root.key, slider.value); start() } }
    }
}
