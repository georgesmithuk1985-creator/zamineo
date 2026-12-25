pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import "../theme"
import "../components"

Item {
    id: page
    property string category: ""
    property bool favourites: false
    readonly property var shown: Store.backgrounds.filter(b => (!category || b.category === category) && (!favourites || b.favorite))
    readonly property bool canGenerate: Store.providers.some(p => p.has_key && p.can_generate !== false)

    DropArea {
        id: drop
        anchors.fill: parent
        keys: ["text/uri-list"]
        onDropped: event => {
            const files = event.urls.filter(u => /\.(jpe?g|png|webp|tiff?|bmp|mp4|mov|m4v|mkv)$/i.test(String(u)))
            if (!files.length) { Ui.say("warning", Store.s.not_a_studio); return }
            event.accept()
            app.importBackgrounds(files, page.category)
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 18
        RowLayout {
            Layout.fillWidth: true
            spacing: 16
            Flow {
                Layout.fillWidth: true
                spacing: 8
                Chip { objectName: "library_all"; text: Store.s.all; on: page.category === "" && !page.favourites; onTriggered: { page.category = ""; page.favourites = false } }
                Chip { objectName: "library_favourites"; text: Store.s.favourites; iconName: "star"; on: page.favourites; onTriggered: page.favourites = !page.favourites }
                Repeater {
                    model: Store.categories.length
                    Chip {
                        objectName: "library_category_" + index
                        required property int index
                        readonly property var c: Store.categories[index] || ({})
                        text: c.name || ""
                        on: page.category === c.id
                        onTriggered: page.category = on ? "" : c.id
                    }
                }
                GIconButton { objectName: "library_new_category"; side: 34; glyph: 17; iconName: "plus"; tone: Theme.textSoft; tip: Store.s.new_category; onTriggered: Ui.ask({ title: Store.s.new_category, icon: "tag", label: Store.s.name, accept: Store.s.add, run: text => app.addCategory(text) }) }
            }
            GButton {
                objectName: "library_ai"
                Layout.alignment: Qt.AlignTop
                tall: 42
                iconName: "sparkles"
                text: Store.s.ai_studio
                blockedReason: page.canGenerate ? "" : Store.s.blocked_no_key
                tip: Store.s.ai_studio_tip
                onTriggered: Ui.ask({ title: Store.s.ai_studio, icon: "sparkles", wide: true, text: Store.s.ai_studio_text, placeholder: Store.s.ai_studio_example, accept: Store.s.ask_price, run: text => app.generateBackgroundQuote(text) })
            }
            GButton { objectName: "library_import"; Layout.alignment: Qt.AlignTop; kind: "primary"; tall: 42; iconName: "image-plus"; text: Store.s.import_studios; onTriggered: Ui.pickStudios(page.category) }
        }
        GridView {
            id: grid
            FollowFocus { area: grid }
            readonly property int columns: Math.max(2, Math.floor((width + 24) / 380))
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.rightMargin: -24
            visible: page.shown.length > 0
            clip: true
            topMargin: 4
            bottomMargin: 24
            cellWidth: Math.floor((width + 0) / columns)
            cellHeight: Math.round((cellWidth - 24) * 9 / 16) + 56 + 22
            boundsBehavior: Flickable.StopAtBounds
            model: page.shown.length
            T.ScrollBar.vertical: GScrollBar {}
            delegate: Item {
                id: slot
                required property int index
                width: grid.cellWidth
                height: grid.cellHeight
                StudioCard {
                    objectName: "studio_" + slot.index
                    width: slot.width - 24
                    anchors.left: parent.left
                    item: page.shown[slot.index] || ({})
                    onClicked: Ui.editStudio(item.id)
                }
            }
        }
        Item {
            visible: page.shown.length === 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            EmptyState {
                anchors.centerIn: parent
                iconName: page.favourites ? "star" : "images"
                title: page.favourites ? Store.s.no_favourites_title : Store.s.library_empty_title
                text: page.favourites ? Store.s.no_favourites_text : Store.s.library_empty_text
                action: page.favourites ? "" : Store.s.import_studios
                actionIcon: "image-plus"
                onTriggered: Ui.pickStudios(page.category)
            }
        }
    }
    Rectangle {
        visible: drop.containsDrag
        anchors.fill: parent
        anchors.margins: -8
        radius: 22
        color: Theme.alpha(Theme.accent, 0.10)
        border.width: 2
        border.color: Theme.accent
        AppText { anchors.centerIn: parent; text: Store.s.drop_studios; size: Theme.heading; strong: true }
    }
}
