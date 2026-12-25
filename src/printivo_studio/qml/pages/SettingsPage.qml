pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Dialogs
import QtQuick.Layouts
import QtQuick.Templates as T
import "../theme"
import "../components"
import "../workspace"

Item {
    id: page
    property string tab: "general"
    property string openProvider: ""
    readonly property var tabs: [{ key: "general", icon: "sliders-horizontal" }, { key: "look", icon: "palette" }, { key: "processing", icon: "cpu" }, { key: "cloud", icon: "cloud" }, { key: "budget", icon: "wallet" }, { key: "about", icon: "info" }]

    function jump() { if (Ui.settingsTab !== "") { tab = Ui.settingsTab; Ui.settingsTab = "" } }
    Component.onCompleted: jump()
    Connections { target: Ui; function onSettingsTabChanged() { page.jump() } }

    component Line: RowLayout {
        id: line
        property string title: ""
        property string note: ""
        default property alias control: slot.data
        Layout.fillWidth: true
        Layout.topMargin: 16
        Layout.bottomMargin: 16
        spacing: 24
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 3
            AppText { Layout.fillWidth: true; text: line.title; size: Theme.strong; font.weight: Font.Medium }
            AppText { visible: text !== ""; Layout.fillWidth: true; text: line.note; color: Theme.textFaint; size: Theme.small; wrapMode: Text.Wrap; elide: Text.ElideNone }
        }
        RowLayout { id: slot; Layout.fillWidth: false }
    }
    component Fact: RowLayout {
        property string label: ""
        property string value: ""
        visible: value !== ""
        Layout.fillWidth: true
        AppText { text: parent.label; color: Theme.textFaint; Layout.preferredWidth: 150 }
        AppText { text: parent.value; Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone }
    }

    Column {
        id: side
        anchors.left: parent.left
        width: 212
        spacing: 4
        Repeater {
            id: keys
            model: page.tabs.length
            T.AbstractButton {
                objectName: "settings_" + item.key
                id: key
                required property int index
                readonly property var item: page.tabs[index]
                readonly property bool on: page.tab === item.key
                width: side.width
                height: 46
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                Accessible.name: caption.text
                Accessible.role: Accessible.PageTab
                Keys.onReturnPressed: click()
                Keys.onUpPressed: if (index > 0) keys.itemAt(index - 1).forceActiveFocus(Qt.TabFocusReason)
                Keys.onDownPressed: if (index < keys.count - 1) keys.itemAt(index + 1).forceActiveFocus(Qt.TabFocusReason)
                onClicked: page.tab = item.key
                Rectangle { anchors.fill: parent; radius: Theme.r2; color: key.on ? Theme.fillHover : key.hovered ? Theme.fill : "transparent"; FocusRing { control: key } }
                Icon { id: glyph; name: key.item.icon; size: 19; tone: key.on ? Theme.accentHigh : Theme.textSoft; anchors { left: parent.left; leftMargin: 15; verticalCenter: parent.verticalCenter } }
                AppText { id: caption; text: Store.s["set_" + key.item.key]; size: Theme.strong; font.weight: key.on ? Font.DemiBold : Font.Normal; color: key.on ? Theme.text : Theme.textSoft; anchors { left: glyph.right; leftMargin: 13; verticalCenter: parent.verticalCenter } }
            }
        }
    }

    PageScroll {
        anchors { left: side.right; leftMargin: 44; right: parent.right; top: parent.top; bottom: parent.bottom }
        contentY: 0
        Loader {
            id: body
            width: Math.min(820, parent.width - 20)
            anchors.left: parent.left
            sourceComponent: ({ general: general, look: look, processing: processing, cloud: cloud, budget: budget, about: about })[page.tab]
            onLoaded: settle.restart()
            NumberAnimation { id: settle; target: body; property: "opacity"; from: 0; to: 1; duration: Theme.smooth }
        }
    }

    Component {
        id: general
        ColumnLayout {
            spacing: 0
            Line {
                title: Store.s.language
                note: Store.s.language_note
                Segmented { objectName: "settings_language"; name: Store.s.language; options: [{ key: "en", label: "English" }, { key: "fa", label: "فارسی" }]; current: Store.fa ? "fa" : "en"; onPicked: key => app.setLanguage(key) }
            }
            Divider {}
            Line {
                title: Store.s.mode
                note: Store.pro ? Store.s.mode_pro_tip : Store.s.mode_easy_tip
                Segmented { objectName: "settings_mode"; name: Store.s.mode; options: [{ key: false, label: Store.s.mode_easy }, { key: true, label: Store.s.mode_pro }]; current: Store.pro; onPicked: key => app.setProMode(key) }
            }
            Divider {}
            Line {
                title: Store.s.data_folder
                note: Fmt.ltr(Store.settings.data_root || "") + (Store.system.disk_free_gb ? "\n" + Fmt.f(Store.s.disk_free, { n: Math.round(Store.system.disk_free_gb) }) : "")
                GButton { objectName: "settings_folder_change"; text: Store.s.change; iconName: "folder"; onTriggered: rootPicker.open() }
                GIconButton { objectName: "settings_folder_open"; iconName: "external-link"; tone: Theme.textSoft; tip: Store.s.show_folder; onTriggered: app.openPath(Store.settings.data_root) }
            }
            Divider {}
            Line {
                title: Store.s.preview_length
                note: Store.s.preview_length_note
                Segmented { objectName: "settings_preview"; name: Store.s.preview_length; latin: false; options: [5, 10, 20, 30].map(v => ({ key: v, label: Fmt.f(Store.s.n_seconds, { n: v }) })); current: Store.settings.preview_seconds; onPicked: key => app.setSetting("preview_seconds", key) }
            }
            Divider {}
            Line { title: Store.s.low_priority; note: Store.s.low_priority_note; GSwitch { objectName: "settings_low_priority"; name: Store.s.low_priority; checked: !!Store.settings.low_priority; onFlipped: on => app.setSetting("low_priority", on) } }
            Divider {}
            Line { title: Store.s.confirm_delete; note: Store.s.confirm_delete_note; GSwitch { objectName: "settings_confirm_delete"; name: Store.s.confirm_delete; checked: !!Store.settings.confirm_delete; onFlipped: on => app.setSetting("confirm_delete", on) } }
            FolderDialog { id: rootPicker; title: Store.s.data_folder; currentFolder: Fmt.folderUrl(Store.settings.data_root); onAccepted: app.chooseDataRoot(selectedFolder) }
        }
    }

    Component {
        id: look
        ColumnLayout {
            spacing: 0
            AppText { text: Store.s.look_title; size: Theme.heading; strong: true }
            AppText { Layout.fillWidth: true; Layout.topMargin: 4; Layout.bottomMargin: 20; text: Store.s.look_note; color: Theme.textFaint; wrapMode: Text.Wrap; elide: Text.ElideNone }
            GridLayout {
                Layout.fillWidth: true
                columns: 3
                columnSpacing: 18
                rowSpacing: 18
                Repeater {
                    model: Theme.keys.length
                    T.AbstractButton {               // a small picture of the window in the colours of the theme
                        id: tile
                        required property int index
                        readonly property string name: Theme.keys[index]
                        readonly property var c: Theme.palette(name)
                        readonly property bool on: Theme.key === name
                        objectName: "theme_" + name
                        Layout.fillWidth: true
                        implicitHeight: 172
                        hoverEnabled: true
                        focusPolicy: Qt.StrongFocus
                        Accessible.name: Store.s["theme_" + name]
                        Accessible.role: Accessible.RadioButton
                        Accessible.checked: on
                        Keys.onReturnPressed: click()
                        onClicked: app.setSetting("theme", name)
                        scale: pressed ? 0.985 : 1
                        Rectangle {
                            id: mini
                            width: parent.width
                            height: 130
                            radius: 18
                            border.width: tile.on ? 3 : 1
                            border.color: tile.on ? Theme.accent : tile.hovered ? Theme.lineStrong : Theme.line
                            gradient: Gradient {
                                GradientStop { position: 0; color: tile.c.top }
                                GradientStop { position: 1; color: Qt.tint(tile.c.low, Theme.alpha(tile.c.glow, 0.75)) }
                            }
                            Rectangle { x: Store.rtl ? parent.width - width - 13 : 13; y: 13; width: 24; height: parent.height - 26; radius: 8; color: tile.c.glass; border.width: 1; border.color: Theme.alpha(tile.c.text, 0.12)
                                Rectangle { width: 12; height: 12; radius: 4; anchors.horizontalCenter: parent.horizontalCenter; y: 7; color: tile.c.accent }
                                Rectangle { width: 10; height: 3; radius: 2; anchors.horizontalCenter: parent.horizontalCenter; y: 32; color: Theme.alpha(tile.c.text, 0.45) }
                                Rectangle { width: 10; height: 3; radius: 2; anchors.horizontalCenter: parent.horizontalCenter; y: 44; color: Theme.alpha(tile.c.text, 0.45) }
                            }
                            Rectangle { x: Store.rtl ? 13 : 49; y: 13; width: parent.width - 62; height: parent.height - 26; radius: 11; color: tile.c.glass; border.width: 1; border.color: Theme.alpha(tile.c.text, 0.12)
                                Column {
                                    spacing: 9
                                    y: 18
                                    x: Store.rtl ? parent.width - width - 16 : 16
                                    width: parent.width - 32
                                    Rectangle { anchors.left: parent.left; width: parent.width * 0.62; height: 7; radius: 4; color: tile.c.text }
                                    Rectangle { anchors.left: parent.left; width: parent.width * 0.85; height: 4; radius: 2; color: tile.c.faint }
                                    Item { width: 1; height: 3 }
                                    Row {
                                        anchors.left: parent.left
                                        spacing: 8
                                        Rectangle { width: 58; height: 19; radius: 7; color: tile.c.accent }
                                        Rectangle { width: 30; height: 19; radius: 7; color: "transparent"; border.width: 1; border.color: tile.c.high }
                                    }
                                }
                            }
                            Rectangle { visible: tile.on; width: 28; height: 28; radius: 14; color: Theme.accent; anchors { right: parent.right; bottom: parent.bottom; margins: 10 } Icon { anchors.centerIn: parent; name: "check"; size: 17; stroke: "3"; tone: Theme.accentInk } }
                            FocusRing { control: tile; around: 18 }
                        }
                        AppText { anchors { left: mini.left; right: mini.right; leftMargin: 4; top: mini.bottom; topMargin: 9 } text: Store.s["theme_" + tile.name]; size: Theme.strong; font.weight: tile.on ? Font.DemiBold : Font.Medium; color: tile.on ? Theme.text : Theme.textSoft }
                    }
                }
            }
        }
    }

    Component {
        id: processing
        ColumnLayout {
            spacing: 0
            Line {
                title: Store.s.default_engine
                note: { const e = Store.engines.find(x => x.key === Store.settings.default_engine); return e ? Fmt.t(e.description) : "" }
                GCombo { objectName: "settings_engine"; implicitWidth: 280; name: Store.s.default_engine; options: Store.engines.filter(e => e.available && e.where === "local").map(e => ({ key: e.key, label: e.name })); current: Store.settings.default_engine; onPicked: key => app.setSetting("default_engine", key) }
            }
            Divider {}
            Line {
                title: Store.s.g_height
                note: Store.s.height_text
                Segmented { objectName: "settings_height"; latin: true; name: Store.s.g_height; options: [720, 1080, 2160].map(h => ({ key: h, label: h === 2160 ? "4K" : Fmt.n(h) })); current: Store.settings.processing_height; onPicked: key => app.setSetting("processing_height", key) }
            }
            Divider {}
            Line { title: Store.s.auto_qc; note: Store.s.auto_qc_note; GSwitch { objectName: "settings_auto_qc"; name: Store.s.auto_qc; checked: !!Store.settings.auto_qc; onFlipped: on => app.setSetting("auto_qc", on) } }
            Divider {}
            AppText { Layout.topMargin: 26; Layout.bottomMargin: 14; text: Store.s.this_pc; size: Theme.heading; strong: true }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 12
                Fact { label: Store.s.graphics; value: Store.system.gpu || "" }
                Fact { label: Store.s.runs_on; value: Store.system.device ? Store.system.device + (Store.system.device_note ? "\n" + Fmt.t(Store.system.device_note) : "") : "" }
                Fact { label: Store.s.engine_loaded; value: Store.system.engine_name || "" }
                Fact { label: Store.s.memory; value: Fmt.f(Store.s.ram_free, { n: Number(Store.system.ram_free_gb || 0).toFixed(1) }) }
                Fact { label: Store.s.disk; value: Fmt.f(Store.s.disk_free, { n: Math.round(Store.system.disk_free_gb || 0) }) }
                Repeater { model: (Store.system.warnings || []).length; Note { required property int index; iconName: "triangle-alert"; tone: Theme.warn; text: Fmt.t(Store.system.warnings[index]) } }
            }
        }
    }

    Component {
        id: cloud
        ColumnLayout {
            spacing: 0
            RowLayout {
                Layout.fillWidth: true
                Layout.bottomMargin: 18
                spacing: 12
                Icon { name: "shield-check"; size: 22; tone: Theme.good; Layout.alignment: Qt.AlignTop }
                AppText { Layout.fillWidth: true; text: Store.s.cloud_rule; color: Theme.textSoft; wrapMode: Text.Wrap; elide: Text.ElideNone }
            }
            Repeater {
                model: Store.providers.length
                ColumnLayout {
                    id: card
                    required property int index
                    readonly property var p: Store.providers[index] || ({})
                    readonly property bool open: page.openProvider === p.key
                    Layout.fillWidth: true
                    spacing: 0
                    Divider {}
                    T.AbstractButton {
                        objectName: "provider_" + card.p.key
                        id: head
                        Layout.fillWidth: true
                        implicitHeight: 72
                        hoverEnabled: true
                        focusPolicy: Qt.StrongFocus
                        Accessible.name: (card.p.name || "") + " " + (card.p.status_text || "")
                        Keys.onReturnPressed: click()
                        onClicked: page.openProvider = card.open ? "" : card.p.key
                        Rectangle { anchors.fill: parent; anchors.topMargin: 6; anchors.bottomMargin: 6; anchors.leftMargin: -14; anchors.rightMargin: -14; radius: Theme.r2; color: head.hovered ? Theme.fill : "transparent"; FocusRing { control: head } }
                        RowLayout {
                            anchors.fill: parent
                            spacing: 16
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 3
                                AppText { Layout.fillWidth: true; text: card.p.name || ""; size: Theme.strong; strong: true }
                                AppText { Layout.fillWidth: true; text: Fmt.t(card.p.purpose); color: Theme.textFaint; size: Theme.small }
                            }
                            Badge { text: Fmt.t(card.p.status_text); tone: card.p.status === "ok" ? Theme.good : card.p.status === "error" ? Theme.bad : Theme.textFaint }
                            Icon { name: "chevron-down"; size: 19; tone: Theme.textFaint; rotation: card.open ? 180 : 0; Behavior on rotation { NumberAnimation { duration: Theme.smooth } } }
                        }
                    }
                    Loader {
                        id: more
                        Layout.fillWidth: true
                        active: card.open
                        visible: active
                        sourceComponent: ColumnLayout {
                            spacing: 14
                            Fact { label: Store.s.price; value: Fmt.t(card.p.price_text) }
                            Fact { label: Store.s.retention; value: Fmt.t(card.p.retention_text) }
                            RowLayout {
                                visible: !!card.p.needs_url
                                Layout.fillWidth: true
                                AppText { text: Store.s.server_url; color: Theme.textFaint; Layout.preferredWidth: 150 }
                                GTextField { objectName: "provider_url"; id: address; Layout.fillWidth: true; latin: true; placeholderText: "https://"; text: card.p.url || ""; onAccepted: app.setProviderUrl(card.p.key, text.trim()) }
                                GButton { objectName: "provider_url_save"; tall: 42; text: Store.s.save; blockedReason: /^https?:\/\/\S+$/.test(address.text.trim()) ? "" : Store.s.blocked_url; onTriggered: app.setProviderUrl(card.p.key, address.text.trim()) }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                AppText { text: Store.s.api_key; color: Theme.textFaint; Layout.preferredWidth: 150 }
                                GTextField {
                                    objectName: "provider_key"
                                    id: secret
                                    property bool open: false
                                    Layout.fillWidth: true
                                    latin: true
                                    iconName: "key-round"
                                    echoMode: open ? TextInput.Normal : TextInput.Password
                                    placeholderText: card.p.has_key ? card.p.masked || "" : Store.s.paste_key
                                    onAccepted: if (text.trim()) { app.saveKey(card.p.key, text.trim()); clear() }
                                    GIconButton { objectName: "provider_key_show"; visible: secret.text !== ""; side: 32; glyph: 17; x: secret.width - 37; y: 5; iconName: secret.open ? "eye-off" : "eye"; tip: secret.open ? Store.s.hide_key : Store.s.show_key; tone: Theme.textSoft; onTriggered: secret.open = !secret.open }
                                }
                                GButton { objectName: "provider_key_save"; tall: 42; kind: secret.text.trim() ? "primary" : "glass"; text: Store.s.save; blockedReason: secret.text.trim() ? "" : Store.s.blocked_no_text; onTriggered: { app.saveKey(card.p.key, secret.text.trim()); secret.clear() } }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                Layout.bottomMargin: 20
                                spacing: 8
                                Item { Layout.preferredWidth: 142 }
                                GButton { objectName: "provider_test"; iconName: "activity"; text: Store.s.test; blockedReason: card.p.has_key || card.p.needs_url ? "" : Store.s.blocked_save_key; onTriggered: app.testProvider(card.p.key) }
                                GButton { objectName: "provider_website"; visible: !!card.p.website; kind: "quiet"; iconName: "external-link"; text: Store.s.get_key; onTriggered: app.openPath(card.p.website) }
                                Item { Layout.fillWidth: true }
                                GButton { objectName: "provider_key_remove"; visible: !!card.p.has_key; kind: "danger"; iconName: "trash-2"; text: Store.s.remove_key; onTriggered: Ui.confirm({ title: Store.s.remove_key, text: Fmt.f(Store.s.remove_key_text, { name: card.p.name }), accept: Store.s.remove, danger: true, icon: "key-round", run: () => app.removeKey(card.p.key) }) }
                            }
                        }
                    }
                }
            }
            Divider {}
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 12
                spacing: 16
                Note { iconName: "lock"; text: Store.s.key_storage }
                GButton { objectName: "help_api"; kind: "quiet"; iconName: "book-open"; text: Store.s.help_api; tip: Store.s.help_api_tip; onTriggered: app.openManual("api") }
            }
        }
    }

    Component {
        id: budget
        ColumnLayout {
            spacing: 0
            AppText { text: Store.s.budget_month; color: Theme.textSoft }
            RowLayout {
                Layout.topMargin: 6
                spacing: 12
                AppText { text: Fmt.t(Store.budget.spent_text); size: 40; large: true; strong: true }
                AppText { text: Fmt.f(Store.s.budget_of, { n: Store.budget.limit_text }); size: Theme.heading; color: Theme.textFaint; Layout.alignment: Qt.AlignBottom; Layout.bottomMargin: 8 }
            }
            Bar { Layout.fillWidth: true; Layout.topMargin: 14; implicitHeight: 8; value: Store.budget.limit > 0 ? Store.budget.spent / Store.budget.limit : 0; tone: value > 0.85 ? Theme.bad : Theme.accent }
            Line {
                Layout.topMargin: 26
                title: Store.s.budget_limit
                note: Store.s.budget_limit_note
                GTextField { objectName: "budget_limit"; id: limit; implicitWidth: 130; latin: true; suffix: "$"; text: Store.budget.limit !== undefined ? Number(Store.budget.limit).toFixed(0) : ""; validator: IntValidator { bottom: 0; top: 10000 } onAccepted: app.setBudget(Number(text)) }
                GButton { objectName: "budget_save"; tall: 42; text: Store.s.save; blockedReason: limit.acceptableInput && Number(limit.text) !== Store.budget.limit ? "" : Store.s.blocked_same; onTriggered: app.setBudget(Number(limit.text)) }
            }
            Divider {}
            AppText { Layout.topMargin: 26; Layout.bottomMargin: 10; text: Store.s.ledger; size: Theme.heading; strong: true }
            AppText { visible: !(Store.budget.ledger || []).length; text: Store.s.ledger_empty; color: Theme.textFaint }
            Repeater {
                model: (Store.budget.ledger || []).length
                ColumnLayout {
                    id: entry
                    required property int index
                    readonly property var e: Store.budget.ledger[index] || ({})
                    Layout.fillWidth: true
                    spacing: 0
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.topMargin: 12
                        Layout.bottomMargin: 12
                        spacing: 18
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            AppText { Layout.fillWidth: true; text: Fmt.t(entry.e.what) }
                            AppText { Layout.fillWidth: true; text: (entry.e.provider || "") + "  ·  " + Fmt.t(entry.e.time_text); size: Theme.small; color: Theme.textFaint }
                        }
                        AppText { wrapMode: Text.Wrap; elide: Text.ElideNone; text: Fmt.t(entry.e.status_text); size: Theme.small; color: Theme.textSoft; Layout.minimumWidth: 180; Layout.maximumWidth: 180 }
                        ColumnLayout {
                            spacing: 2
                            Layout.minimumWidth: 130
                            Layout.maximumWidth: 130
                            AppText { Layout.fillWidth: true; text: Fmt.t(entry.e.actual_text) || Store.s.unknown; font.weight: Font.Medium; horizontalAlignment: Text.AlignRight }
                            AppText { Layout.fillWidth: true; text: Fmt.f(Store.s.estimated, { n: entry.e.estimate_text }); size: Theme.small; color: Theme.textFaint; horizontalAlignment: Text.AlignRight }
                        }
                    }
                    Divider {}
                }
            }
        }
    }

    Component {
        id: about
        ColumnLayout {
            spacing: 0
            RowLayout {
                spacing: 22
                Image { source: "image://brand/icon"; sourceSize: Qt.size(400, 400); Layout.preferredWidth: 104; Layout.preferredHeight: 104; mipmap: true }
                ColumnLayout {
                    spacing: 4
                    AppText { text: Store.s.app_name; size: 26; large: true; strong: true }
                    AppText { text: Fmt.f(Store.s.version, { n: Store.system.version }); color: Theme.textSoft }
                }
            }
            AppText { Layout.fillWidth: true; Layout.topMargin: 22; Layout.bottomMargin: 10; text: Store.s.about_text; color: Theme.textSoft; wrapMode: Text.Wrap; elide: Text.ElideNone }
            Line { title: Store.s.about_maker; note: app.maker.name; GButton { objectName: "about_open"; iconName: "circle-user-round"; text: Store.s.about_meet; onTriggered: app.go("about") } }
            Divider {}
            Line { title: Store.s.help; note: Store.s.help_note; GButton { objectName: "help_manual"; iconName: "book-open"; text: Store.s.open; onTriggered: app.openManual("manual") } }
            Divider {}
            Line { title: Store.s.help_trouble; note: Store.s.help_trouble_note; GButton { objectName: "help_trouble"; iconName: "life-buoy"; text: Store.s.open; onTriggered: app.openManual("trouble") } }
            Divider {}
            Line { title: Store.s.licences; note: Store.s.licences_note; GButton { objectName: "about_licences"; iconName: "file-text"; text: Store.s.licences_open; onTriggered: Ui.confirm({ title: Store.s.licences, text: Store.s.licences_text, accept: Store.s.done, icon: "file-text", single: true }) } }
            Divider {}
            Line { title: Store.s.diagnostics; note: Store.s.diagnostics_note; GButton { objectName: "about_diagnostics"; iconName: "save"; text: Store.s.diagnostics_save; onTriggered: app.saveDiagnostics() } }
        }
    }
}
