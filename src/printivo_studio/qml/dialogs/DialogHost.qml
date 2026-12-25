import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// All modal dialogs. Pages raise them through Ui, the cloud quote opens itself when the controller has one.
Item {
    id: host

    Connections {
        target: Ui
        function onConfirm(spec) { yesNo.spec = spec; yesNo.open() }
        function onAsk(spec) { question.spec = spec; field.text = spec.value || ""; question.open(); field.forceActiveFocus(); field.selectAll() }
        function onEditStudio(id) { editor.show(id) }
    }
    Connections {
        target: Store
        function onQuoteChanged() { host.quote() }
    }
    function quote() { if (Store.quote.token) { if (!cloud.opened) cloud.open() } else cloud.close() }
    Component.onCompleted: quote()

    GDialog {
        id: yesNo
        property var spec: ({})
        title: spec.title || ""
        iconName: spec.icon || "info"
        iconTone: spec.danger ? Theme.bad : Theme.accentHigh
        AppText { Layout.fillWidth: true; text: Fmt.t(yesNo.spec.text); wrapMode: Text.Wrap; elide: Text.ElideNone; color: Theme.textSoft; size: Theme.strong }
        RowLayout {
            visible: !!yesNo.spec.note
            Layout.fillWidth: true
            spacing: 10
            Icon { name: "shield-check"; size: 19; tone: Theme.good; Layout.alignment: Qt.AlignTop; Layout.topMargin: 2 }
            AppText { Layout.fillWidth: true; text: Fmt.t(yesNo.spec.note); wrapMode: Text.Wrap; elide: Text.ElideNone }
        }
        actions: [
            Item { Layout.fillWidth: true },
            GButton { objectName: "confirm_no"; visible: !yesNo.spec.single; kind: "quiet"; tall: 42; text: Store.s.back; onTriggered: yesNo.close() },
            GButton { objectName: "confirm_yes"; kind: yesNo.spec.danger ? "danger" : "primary"; tall: 42; text: yesNo.spec.accept || ""; onTriggered: { const run = yesNo.spec.run; yesNo.close(); if (run) run() } }
        ]
    }

    GDialog {
        id: question
        property var spec: ({})
        function accept() { const run = spec.run, value = field.text.trim(); if (!value) return; close(); run(value) }
        title: spec.title || ""
        iconName: spec.icon || "pencil"
        width: spec.wide ? 580 : 480
        AppText { visible: !!question.spec.text; Layout.fillWidth: true; text: Fmt.t(question.spec.text); wrapMode: Text.Wrap; elide: Text.ElideNone; color: Theme.textSoft }
        GTextField { objectName: "ask_field"; id: field; Layout.fillWidth: true; implicitHeight: 46; placeholderText: question.spec.placeholder || question.spec.label || ""; onAccepted: question.accept() }
        actions: [
            Item { Layout.fillWidth: true },
            GButton { objectName: "ask_no"; kind: "quiet"; tall: 42; text: Store.s.back; onTriggered: question.close() },
            GButton { objectName: "ask_yes"; kind: "primary"; tall: 42; text: question.spec.accept || ""; blockedReason: field.text.trim() ? "" : Store.s.blocked_empty; onTriggered: question.accept() }
        ]
    }

    CloudDialog { id: cloud }
    StudioEditor { id: editor }
}
