import QtQuick
import "../theme"

// Base text. AlignLeft is mirrored to the right in Persian, also for Latin file names.
Text {
    property real size: Theme.body
    property bool strong: false
    color: Theme.text
    property bool large: false            // the wider cut of the font, for headings
    font.family: Theme.face(text, large)
    font.pixelSize: size
    font.weight: strong ? Font.DemiBold : Font.Normal
    horizontalAlignment: Text.AlignLeft
    verticalAlignment: Text.AlignVCenter
    elide: Text.ElideRight
    textFormat: Text.PlainText
    lineHeight: wrapMode === Text.NoWrap ? 1.0 : (Store.fa ? 1.12 : 1.22)
}
