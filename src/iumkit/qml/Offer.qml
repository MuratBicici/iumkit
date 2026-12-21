import QtQuick
import QtQuick.Window
import Ium

// Asked once: should Corium run the modules together? A small card in the corner of the screen. It does not take the focus, and it
// goes by itself after a while unless the pointer is on it or something is being installed.
Window {
    id: card
    objectName: "offerCard"
    property real shown: 0
    readonly property var t: i18n.t
    readonly property var c: theme.colors
    readonly property bool working: ["looking", "loading", "installing"].indexOf(offer.state) >= 0
    signal gone()
    function arrive() { leaving.stop(); arriving.restart() }
    function leave() { arriving.stop(); leaving.restart() }
    function words(text) { return text.replace("{host}", offer.host).replace("{names}", offer.names).replace("{part}", Math.round(offer.part * 100)) }
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
    color: "transparent"
    title: offer.host

    NumberAnimation { id: arriving; target: card; property: "shown"; to: 1; duration: 560; easing.type: Easing.OutQuint }
    SequentialAnimation {
        id: leaving
        NumberAnimation { target: card; property: "shown"; to: 0; duration: 220; easing.type: Easing.InCubic }
        ScriptAction { script: card.gone() }
    }
    Timer { interval: 45000; running: !over.hovered && !card.working; onTriggered: card.leave() }

    Rectangle {
        x: 12 + (1 - card.shown) * 60; y: 12; width: parent.width - 24; height: parent.height - 24; radius: 24
        opacity: card.shown; color: card.c.base; border { width: 1; color: card.c.border }
        HoverHandler { id: over }
        Label { id: head; x: 20; y: 16; width: parent.width - 40; elide: Text.ElideRight; text: card.words(card.t.offer_title); font { pixelSize: 16; weight: Font.Bold } }
        Label {
            objectName: "offerWords"
            x: 20; anchors { top: head.bottom; topMargin: 5 } width: parent.width - 40; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight
            color: card.c.muted; font.pixelSize: 13; text: card.words(offer.state ? card.t["offer_" + offer.state] : card.t.offer_hint)
        }
        Rectangle {
            visible: offer.state === "loading"; x: 20; width: parent.width - 40; height: 4; radius: 2; color: card.c.hover
            anchors { bottom: parent.bottom; bottomMargin: 26 }
            Rectangle { height: 4; radius: 2; width: parent.width * offer.part; color: card.c.accent }
        }
        Row {
            visible: !card.working; spacing: 8
            anchors { right: parent.right; rightMargin: 16; bottom: parent.bottom; bottomMargin: 14 }
            Pill { objectName: "offerStay"; implicitHeight: 34; side: 15; text: offer.state ? card.t.offer_close : card.t.offer_stay; onClicked: card.leave() }
            Pill { objectName: "offerGo"; implicitHeight: 34; side: 15; strong: true; visible: offer.state === ""; text: card.words(card.t.offer_go); onClicked: offer.start() }
        }
    }
}
