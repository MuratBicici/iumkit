import QtQuick

// A module's settings: a title with a way back, the module's own groups, then what every module has.
// The module gives the page its place and, to match its own window, the corner radius, the title's size and its own back button.
Item {
    id: page
    default property alias groups: own.data
    property real settingsCorner: 18            // the groups inside look for this name
    property real titleSize: 21
    property real spacing: 14
    property string title: i18n.t.settings
    property Component backButton: Pill { icon: "back"; implicitHeight: 32; onClicked: page.back() }
    property bool shared: true                  // false: only the module's own groups (Corium adds the shared ones itself)
    readonly property real wanted: head.height + spacing + body.height   // the height that shows all of it
    signal back()

    onVisibleChanged: if (visible) flick.contentY = 0

    Item {
        id: head
        width: parent.width; height: 36
        Loader { id: backLoader; objectName: "backButton"; anchors.verticalCenter: parent.verticalCenter; sourceComponent: page.backButton
            function press() { page.back() } }
        Label { anchors { left: backLoader.right; leftMargin: 14; verticalCenter: parent.verticalCenter } text: page.title; font { pixelSize: page.titleSize; weight: Font.Bold } }
    }
    Flickable {
        id: flick
        objectName: "settingsScroll"
        anchors { left: parent.left; right: parent.right; top: head.bottom; topMargin: page.spacing; bottom: parent.bottom }
        contentHeight: body.height; clip: contentHeight > height + 1
        interactive: contentHeight > height + 1; boundsBehavior: Flickable.StopAtBounds
        Column {
            id: body
            width: flick.width; spacing: page.spacing
            Column { id: own; width: parent.width; spacing: page.spacing }
            Loader {  // made when the settings are opened the first time, so the module's window opens as quickly as before
                width: parent.width
                active: page.shared && (page.visible || item !== null)
                sourceComponent: SharedSettings { width: body.width; spacing: page.spacing }
            }
        }
    }
    Rectangle {  // more below
        id: more
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: 36; opacity: flick.interactive && !flick.atYEnd ? 1 : 0; visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 160 } }
        readonly property color ground: theme.colors.base
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.rgba(more.ground.r, more.ground.g, more.ground.b, 0) }
            GradientStop { position: 1; color: more.ground }
        }
    }
}
