import QtQuick

// Rounded button with a text, an icon or both
Rectangle {
    id: pill
    property string text: ""
    property string icon: ""
    property bool on: false
    property bool strong: false
    property real side: icon && !text ? 0 : 17
    readonly property var c: theme.colors
    readonly property color ink: on || strong ? c.base : c.text
    signal clicked()
    function faded(hex, a) { const q = Qt.color(hex); return Qt.rgba(q.r, q.g, q.b, a) }

    implicitHeight: 36
    implicitWidth: icon && !text ? implicitHeight : row.implicitWidth + side * 2
    radius: height / 2
    color: on || strong ? c.accent : faded(mouse.containsMouse ? c.hover : c.base, mouse.containsMouse ? 0.95 : 0.78)
    border { width: 1; color: on || strong ? c.accent : c.border }
    opacity: enabled ? 1 : 0.45
    scale: mouse.pressed ? 0.94 : 1
    Behavior on color { ColorAnimation { duration: 160 } }
    Behavior on scale { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 8
        Icon { name: pill.icon; visible: name !== ""; color: pill.ink; size: 18; anchors.verticalCenter: parent.verticalCenter }
        Text {
            visible: text !== ""; text: pill.text; textFormat: Text.PlainText; color: pill.ink
            anchors.verticalCenter: parent.verticalCenter
            width: Math.min(implicitWidth, 300); elide: Text.ElideMiddle
            font { family: "Segoe UI Variable"; pixelSize: 14; weight: Font.DemiBold }
        }
    }
    MouseArea { id: mouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: pill.clicked() }
}
