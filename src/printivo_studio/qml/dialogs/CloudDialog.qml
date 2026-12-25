import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"
import "../workspace"

// Nothing leaves this PC and nothing is paid until both boxes are ticked here.
GDialog {
    id: root
    readonly property var quote: Store.quote
    property bool answered: false
    title: Store.s.cloud_title
    iconName: "cloud-upload"
    width: 620
    closable: true
    onAboutToShow: { answered = false; upload.checked = false; cost.checked = false }
    onClosed: if (!answered && quote.token) app.declineCloud()

    component Fact: RowLayout {
        id: fact
        property string label: ""
        property string value: ""
        property string iconName: ""
        property bool latin: false          // an address keeps its digits and its direction
        visible: value !== ""
        Layout.fillWidth: true
        spacing: 12
        Icon { name: fact.iconName; size: 18; tone: Theme.textFaint; Layout.alignment: Qt.AlignTop; Layout.topMargin: 2 }
        AppText { text: fact.label; color: Theme.textSoft; Layout.preferredWidth: 156; Layout.alignment: Qt.AlignTop }
        AppText { text: fact.latin ? Fmt.ltr(fact.value) : Fmt.t(fact.value); Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone }
    }

    AppText { Layout.fillWidth: true; text: Store.s.cloud_text; color: Theme.textSoft; wrapMode: Text.Wrap; elide: Text.ElideNone }
    Fact { iconName: "cloud"; label: Store.s.cloud_service; value: (root.quote.provider || "") + (root.quote.engine ? "  ·  " + root.quote.engine : "") }
    Fact { iconName: "file-video"; label: Store.s.cloud_what; value: root.quote.what_is_sent || "" }
    Fact { iconName: "external-link"; label: Store.s.cloud_where; latin: true; value: root.quote.destination || "" }
    Fact { iconName: "timer"; label: Store.s.cloud_keep; value: root.quote.retention_text || "" }
    Rectangle {
        Layout.fillWidth: true
        implicitHeight: Math.max(74, costs.implicitHeight + 30)
        radius: Theme.r3
        color: Theme.sink(0.26)
        border.width: 1
        border.color: root.quote.over_limit ? Theme.alpha(Theme.bad, 0.5) : Theme.line
        RowLayout {
            id: costs
            anchors { left: parent.left; right: parent.right; leftMargin: 20; rightMargin: 20; verticalCenter: parent.verticalCenter }
            spacing: 20
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 3
                AppText { text: Store.s.cloud_cost; color: Theme.textSoft }
                AppText { text: Fmt.t(root.quote.unit_text); size: Theme.small; color: Theme.textSoft; Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone }
            }
            AppText { text: Fmt.t(root.quote.estimate_text); size: 26; large: true; strong: true }
        }
    }
    Repeater {
        model: (root.quote.warnings || []).length
        Note { required property int index; iconName: "triangle-alert"; tone: Theme.warn; text: Fmt.t(root.quote.warnings[index]) }
    }
    AppText { visible: !!root.quote.over_limit; Layout.fillWidth: true; text: Store.s.cloud_over; color: Theme.bad; wrapMode: Text.Wrap; elide: Text.ElideNone }
    GCheck { objectName: "cloud_yes_upload"; id: upload; Layout.fillWidth: true; text: Store.s.cloud_yes_upload }
    GCheck { objectName: "cloud_yes_cost"; id: cost; Layout.fillWidth: true; text: Store.s.cloud_yes_cost }

    actions: [
        AppText { text: Fmt.f(Store.s.cloud_budget, { n: Store.budget.remaining !== undefined ? "$" + Number(Store.budget.remaining).toFixed(2) : "" }); size: Theme.small; color: Theme.textFaint; Layout.fillWidth: true },
        GButton { objectName: "cloud_no"; kind: "quiet"; tall: 44; text: Store.s.cloud_no; onTriggered: { root.answered = true; app.declineCloud(); root.close() } },
        GButton {
            objectName: "cloud_yes"
            kind: "primary"; tall: 44; text: Store.s.cloud_go
            blockedReason: root.quote.over_limit ? Store.s.cloud_over : upload.checked && cost.checked ? "" : Store.s.blocked_ticks
            onTriggered: { root.answered = true; app.approveCloud(root.quote.token, upload.checked, cost.checked); root.close() }
        }
    ]
}
