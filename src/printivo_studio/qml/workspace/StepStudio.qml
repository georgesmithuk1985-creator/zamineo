pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import "../theme"
import "../components"

ColumnLayout {
    id: root
    property string category: ""
    readonly property var shown: Store.backgrounds.filter(b => !category || (category === "*" ? b.favorite : b.category === category))
    spacing: 14
    PanelTitle { title: Store.s.choose_studio }
    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        GCombo {
            objectName: "step2_category"
            Layout.fillWidth: true
            name: Store.s.category
            options: [{ key: "", label: Store.s.all_studios }, { key: "*", label: Store.s.favourites }].concat(Store.categories.map(c => ({ key: c.id, label: c.name })))
            current: root.category
            onPicked: key => root.category = key
        }
        GIconButton { objectName: "step2_import"; side: 42; iconName: "image-plus"; tip: Store.s.import_studios; background: Rectangle { radius: Theme.r2; color: parent.hovered ? Theme.fillHover : Theme.fill; border.width: 1; border.color: Theme.line; FocusRing { control: parent.parent } } onTriggered: Ui.pickStudios(root.category === "*" ? "" : root.category) }
    }
    GridView {
        id: grid
        FollowFocus { area: grid }
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.leftMargin: -5
        Layout.rightMargin: -15
        clip: true
        cellWidth: Math.floor((width - 10) / 2)
        cellHeight: Math.round((cellWidth - 12) * 9 / 16) + 40
        topMargin: 5
        boundsBehavior: Flickable.StopAtBounds
        model: root.shown.length
        T.ScrollBar.vertical: GScrollBar {}
        delegate: Item {
            id: slot
            required property int index
            width: grid.cellWidth
            height: grid.cellHeight
            StudioCard {
                objectName: "step2_studio_" + index
                compact: true
                width: slot.width - 12
                anchors.horizontalCenter: parent.horizontalCenter
                item: root.shown[slot.index] || ({})
                chosen: item.id === Store.project.background_id
                onClicked: app.selectBackground(item.id)
                onDoubleClicked: Ui.editStudio(item.id)
            }
        }
        AppText { visible: root.shown.length === 0; anchors.centerIn: parent; width: parent.width - 40; text: root.category === "*" ? Store.s.no_favourites_text : Store.s.library_empty_text; color: Theme.textSoft; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter }
    }
    Divider {}
    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            AppText { Layout.fillWidth: true; text: Store.s.natural_match; font.weight: Font.Medium; wrapMode: Text.Wrap; elide: Text.ElideNone }
            AppText { Layout.fillWidth: true; text: Store.s.natural_match_text; size: Theme.small; color: Theme.textFaint; wrapMode: Text.Wrap; elide: Text.ElideNone }
        }
        GSwitch { objectName: "step2_natural"; Layout.alignment: Qt.AlignTop; name: Store.s.natural_match; checked: !!Store.project.natural_match; onFlipped: on => { Ui.lookTouched(); app.setNaturalMatch(on) } }
    }
    GButton { objectName: "step2_next"; Layout.fillWidth: true; kind: "primary"; tall: 52; text: Store.s.next_ai; iconName: "arrow-right"; iconLast: true; directional: true; blockedReason: Store.stepBlocked(3); onTriggered: app.goStep(3) }
}
