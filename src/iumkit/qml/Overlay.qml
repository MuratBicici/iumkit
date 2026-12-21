import QtQuick

Window {
    readonly property Item content: loader.item
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
    color: "transparent"
    visible: false
    Loader { id: loader; anchors.fill: parent; focus: true; source: overlaySource }
}
