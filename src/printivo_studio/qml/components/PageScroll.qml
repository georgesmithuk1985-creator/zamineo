import QtQuick
import QtQuick.Templates as T

// Vertical page scrolling with wheel, touch pad and the thin bar.
Flickable {
    id: root
    default property alias body: holder.data
    property real bottomSpace: 28
    property real gutter: 0            // room for the bar beside the content
    contentWidth: width
    contentHeight: holder.height + bottomSpace
    boundsBehavior: Flickable.StopAtBounds
    clip: true
    flickableDirection: Flickable.VerticalFlick
    T.ScrollBar.vertical: GScrollBar {}
    flickableChildren: [FollowFocus { area: root }]
    Item { id: holder; x: root.LayoutMirroring.enabled ? root.gutter : 0; width: root.width - root.gutter; height: childrenRect.height }
}
