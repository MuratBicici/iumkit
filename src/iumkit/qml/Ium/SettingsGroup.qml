import QtQuick

// Settings that belong together, on a quiet card under a small title
Column {
    id: group
    default property alias rows: inner.data
    property string title: ""
    property real corner: 18
    width: parent ? parent.width : 0
    spacing: 7
    Component.onCompleted: {
        for (let p = parent; p; p = p.parent)
            if (p.settingsCorner !== undefined) { corner = Qt.binding(() => p.settingsCorner); return }
    }

    Label { x: 4; visible: group.title !== ""; font.pixelSize: 13; color: theme.colors.accent; text: group.title }
    Rectangle {
        readonly property color ground: theme.colors.surface
        width: parent.width; height: inner.height + 28; radius: group.corner
        color: Qt.rgba(ground.r, ground.g, ground.b, 0.62)
        Column { id: inner; x: 14; y: 14; width: parent.width - 28; spacing: 12 }
    }
}
