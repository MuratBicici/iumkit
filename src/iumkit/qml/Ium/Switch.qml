import QtQuick

Rectangle {
    id: sw
    property bool on: false
    readonly property var c: theme.colors
    signal toggled(bool on)
    implicitWidth: 46; implicitHeight: 26; radius: 13
    color: on ? c.accent : c.surface
    border { width: 1; color: on ? c.accent : c.border }
    Behavior on color { ColorAnimation { duration: 180 } }
    Rectangle {
        width: press.pressed ? 22 : 18; height: 18; radius: 9; y: 4
        x: sw.on ? sw.width - width - 4 : 4
        color: sw.on ? sw.c.base : sw.c.muted
        Behavior on x { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
        Behavior on width { NumberAnimation { duration: 120 } }
    }
    MouseArea { id: press; anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: sw.toggled(!sw.on) }
}
