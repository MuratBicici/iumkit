import QtQuick

// A small picture on whole screen pixels. At 150 % many places fall between two pixels, and a picture drawn there is blurred.
// The size is rounded to whole pixels, and the picture is moved by less than one pixel to where they begin.
// Give it `size`; the file (or SVG text) goes into `source`.
Image {
    id: crisp
    property real size: 20
    property bool painted: false              // there is a picture to see: also the old one, while the new one loads
    onStatusChanged: if (status === Image.Ready) painted = true; else if (status !== Image.Loading) painted = false
    Component.onCompleted: if (status === Image.Ready) painted = true
    readonly property int dots: Math.max(1, Math.round(size * Screen.devicePixelRatio))
    width: dots / Screen.devicePixelRatio; height: width
    sourceSize: Qt.size(dots, dots)
    smooth: true
    retainWhileLoading: true  // SVG text is loaded in the background: without this the picture is gone for a moment whenever its colour or shape changes
    transform: Translate { id: shift }

    function settle() {
        if (!visible || !parent) return
        const at = parent.mapToItem(null, x, y), beside = parent.mapToItem(null, x + 64, y), ratio = Screen.devicePixelRatio
        // While something around it is being scaled or turned there are no whole pixels to find
        const plain = Math.abs(beside.x - at.x - 64) < 0.01 && Math.abs(beside.y - at.y) < 0.01
        const right = plain ? Math.round(at.x * ratio) / ratio - at.x : 0, down = plain ? Math.round(at.y * ratio) / ratio - at.y : 0
        if (Math.abs(right - shift.x) > 0.001) shift.x = right
        if (Math.abs(down - shift.y) > 0.001) shift.y = down
    }
    Connections {  // before every frame that is drawn: the place may have changed anywhere above
        target: crisp.visible ? crisp.Window.window : null
        function onAfterAnimating() { crisp.settle() }
    }
}
