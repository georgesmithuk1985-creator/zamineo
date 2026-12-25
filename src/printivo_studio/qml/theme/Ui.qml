pragma Singleton
import QtQuick

// Small window-wide state and requests that any page may raise. Main.qml answers them.
QtObject {
    property Item roomBlur: null        // out-of-focus room, sampled by glass panels
    property Item sceneBlur: null       // out-of-focus page, sampled by dialogs
    property bool immersive: false      // the viewer fills the window
    property Item stage: null           // where it goes then
    property bool picking: false        // a native file dialog is open
    property int dialogs: 0             // open modal dialogs
    property string exportFolder: ""    // chosen in this session
    property var exportChoice: null     // size, codec and so on of the save page, kept while other pages are open
    property string settingsTab: ""     // section that Settings opens next
    function look() { settingsTab = "look"; app.go("settings") }

    signal confirm(var spec)            // {title, text, note, icon, accept, danger, run()}
    signal ask(var spec)                // {title, text, label, value, placeholder, accept, run(text)}
    signal pickVideo()
    signal pickStudios(string category)
    signal relink()
    signal editStudio(var id)
    signal lookTouched()                // a look value was moved by hand: show it live
    signal say(string kind, string text)    // a message raised by the interface itself
    signal tip(Item target, string text)
    signal untip(Item target)
}
