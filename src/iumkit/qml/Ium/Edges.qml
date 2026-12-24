import QtQuick

// Lies over something that scrolls and shows that there is more: the last rows fade into the card, and once it is
// scrolled a thin line marks where the rows go under what stands above.
Item {
    id: edges
    required property Flickable flick
    property color ground: theme.colors.base   // the card behind the last rows
    property real depth: 36
    property real corner: 0                    // round lower corners, when it reaches the card's own
    property bool fades: true                  // false: only the line above, the owner draws the end itself
    readonly property bool scrolls: flick.contentHeight > flick.height + 1
    function faded(q, a) { return Qt.rgba(q.r, q.g, q.b, a) }
    parent: flick.parent
    x: flick.x; y: flick.y; width: flick.width; height: flick.height; z: flick.z + 1
    visible: flick.visible; opacity: flick.opacity

    Rectangle {
        objectName: "moreAbove"
        readonly property color line: theme.colors.border
        width: parent.width; height: 1; color: edges.faded(line, 0.8)
        opacity: edges.scrolls && !edges.flick.atYBeginning ? 1 : 0; visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 160 } }
    }
    Rectangle {
        objectName: "moreBelow"
        y: parent.height - height + 0.5   // half a pixel over, or a line of the rows stays at 150 %
        width: parent.width; height: Math.min(edges.depth, parent.height); bottomLeftRadius: edges.corner; bottomRightRadius: edges.corner
        opacity: edges.fades && edges.scrolls && !edges.flick.atYEnd ? 1 : 0; visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 160 } }
        gradient: Gradient {
            GradientStop { position: 0; color: edges.faded(edges.ground, 0) }
            GradientStop { position: 0.95; color: edges.ground }
        }
    }
}
