import QtQuick

// Rounded button with a text, an icon or both
Rectangle {
    id: pill
    property string text: ""
    property string icon: ""
    property bool on: false
    property bool strong: false
    property real side: bare ? 0 : 17
    readonly property var c: theme.colors
    readonly property color ink: on || strong ? c.base : c.text
    readonly property bool bare: icon !== "" && !text
    // The middle of an even number of pixels is no place for an odd picture: it would sit half a pixel off
    function fitting(want) {
        const ratio = Screen.devicePixelRatio, dots = Math.round(want * ratio)
        return bare && (dots + Math.round(height * ratio)) % 2 ? (want * ratio < dots ? dots - 1 : dots + 1) / ratio : want
    }
    signal clicked()
    function faded(hex, a) { const q = Qt.color(hex); return Qt.rgba(q.r, q.g, q.b, a) }

    implicitHeight: 36
    implicitWidth: bare ? implicitHeight : row.implicitWidth + side * 2
    radius: bare && mouse.containsMouse ? height * 0.32 : height / 2  // a button with only an icon gets squarer under the pointer
    color: on || strong ? c.accent : faded(mouse.containsMouse ? c.hover : c.base, mouse.containsMouse ? 0.95 : 0.78)
    border { width: 1; color: on || strong ? c.accent : c.border }
    opacity: enabled ? 1 : 0.45
    scale: mouse.pressed ? 0.94 : 1
    Behavior on radius { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
    Behavior on color { ColorAnimation { duration: 160 } }
    Behavior on scale { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
    transform: Translate { id: shift }
    Connections {  // a button with only an icon lies on whole pixels itself, or its icon could not lie in its middle (see Crisp)
        target: pill.visible && pill.bare ? pill.Window.window : null
        function onAfterAnimating() {
            const at = pill.parent.mapToItem(null, pill.x, pill.y), beside = pill.parent.mapToItem(null, pill.x + 64, pill.y), ratio = Screen.devicePixelRatio
            const plain = Math.abs(beside.x - at.x - 64) < 0.01 && Math.abs(beside.y - at.y) < 0.01
            const right = plain ? Math.round(at.x * ratio) / ratio - at.x : 0, down = plain ? Math.round(at.y * ratio) / ratio - at.y : 0
            if (Math.abs(right - shift.x) > 0.001) shift.x = right
            if (Math.abs(down - shift.y) > 0.001) shift.y = down
        }
    }
    Row {
        id: row
        anchors { centerIn: parent; alignWhenCentered: !pill.bare }
        spacing: 8
        Icon { id: sign; name: pill.icon; visible: name !== ""; color: pill.ink; size: pill.fitting(18); anchors { verticalCenter: parent.verticalCenter; alignWhenCentered: !pill.bare } }
        Text {
            visible: text !== ""; text: pill.text; textFormat: Text.PlainText; color: pill.ink
            anchors.verticalCenter: parent.verticalCenter
            width: Math.min(implicitWidth, 300); elide: Text.ElideMiddle
            font { family: "Segoe UI Variable"; pixelSize: 14; weight: Font.DemiBold }
        }
    }
    MouseArea { id: mouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: pill.clicked()
        onContainsMouseChanged: if (pill.icon === "settings") sign.turn(containsMouse) }
}
