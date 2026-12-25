import QtQuick

// Small SVG pictures. Not QtQuick.Shapes: shapes stay empty after the window gave its graphics memory back.
Crisp {
    id: icon
    property string name: ""
    property color color: "white"
    property bool filled: false
    // Computed, not drawn by eye: 24 units, ink around 12,12. The gear: 8 teeth between the circles 6.8 and 9.2 (half as wide as 1.5 and 1.1), a hole of 3.2
    readonly property var paths: ({
        heart: "M12 20.5 C5 15.5 3 12 3 8.8 A4.8 4.8 0 0 1 12 6.5 A4.8 4.8 0 0 1 21 8.8 C21 12 19 15.5 12 20.5 Z",
        morning: "M4 18 H20 M7 18 A5 5 0 0 1 17 18 M12 9 V4 M9.5 6.5 L12 4 L14.5 6.5 M5 11.5 L6.4 12.9 M19 11.5 L17.6 12.9 M8 21.5 H16",
        day: "M16 12 A4 4 0 1 1 8 12 A4 4 0 1 1 16 12 M12 3 V5 M12 19 V21 M3 12 H5 M19 12 H21 M5.6 5.6 L7 7 M17 17 L18.4 18.4 M5.6 18.4 L7 17 M17 7 L18.4 5.6",
        evening: "M4 18 H20 M7 18 A5 5 0 0 1 17 18 M12 4 V9 M9.5 6.5 L12 9 L14.5 6.5 M5 11.5 L6.4 12.9 M19 11.5 L17.6 12.9 M8 21.5 H16",
        night: "M20 14.5 A8.5 8.5 0 1 1 9.5 4 A6.8 6.8 0 0 0 20 14.5 Z",
        settings: "M10.5 5.368 L10.9 2.866 A9.2 9.2 0 0 1 13.1 2.866 L13.5 5.368 A6.8 6.8 0 0 1 15.629 6.249 L17.681 4.763 A9.2 9.2 0 0 1 19.237 6.319 L17.751 8.371 A6.8 6.8 0 0 1 18.632 10.5 L21.134 10.9 A9.2 9.2 0 0 1 21.134 13.1 L18.632 13.5 A6.8 6.8 0 0 1 17.751 15.629 L19.237 17.681 A9.2 9.2 0 0 1 17.681 19.237 L15.629 17.751 A6.8 6.8 0 0 1 13.5 18.632 L13.1 21.134 A9.2 9.2 0 0 1 10.9 21.134 L10.5 18.632 A6.8 6.8 0 0 1 8.371 17.751 L6.319 19.237 A9.2 9.2 0 0 1 4.763 17.681 L6.249 15.629 A6.8 6.8 0 0 1 5.368 13.5 L2.866 13.1 A9.2 9.2 0 0 1 2.866 10.9 L5.368 10.5 A6.8 6.8 0 0 1 6.249 8.371 L4.763 6.319 A9.2 9.2 0 0 1 6.319 4.763 L8.371 6.249 A6.8 6.8 0 0 1 10.5 5.368 Z M15.2 12 A3.2 3.2 0 1 1 8.8 12 A3.2 3.2 0 1 1 15.2 12",
        colors: "M12 3 C16 8 18.5 11 18.5 14.5 A6.5 6.5 0 0 1 5.5 14.5 C5.5 11 8 8 12 3 Z M9 15 A3 3 0 0 0 12 18",
        close: "M6 6 L18 18 M18 6 L6 18",
        folder: "M3 7 A2 2 0 0 1 5 5 H9 L11 7.5 H19 A2 2 0 0 1 21 9.5 V17 A2 2 0 0 1 19 19 H5 A2 2 0 0 1 3 17 Z",
        plus: "M12 5 V19 M5 12 H19",
        down: "M12 4 V19 M6 13 L12 19 L18 13",
        up: "M12 20 V5 M6 11 L12 5 L18 11",
        back: "M14.5 5 L8 12 L14.5 19",
        app: "M3.5 6.5 A2 2 0 0 1 5.5 4.5 H18.5 A2 2 0 0 1 20.5 6.5 V17.5 A2 2 0 0 1 18.5 19.5 H5.5 A2 2 0 0 1 3.5 17.5 Z M3.5 9 H20.5",
        plug: "M9 3 V8 M15 3 V8 M6 8 H18 V11 A6 6 0 0 1 6 11 Z M12 17 V21",
        bolt: "M13 3 L5.5 13.5 H11.5 L10.5 21 L18.5 10 H12.5 Z",
        picture: "M5 4.5 H19 A2 2 0 0 1 21 6.5 V17.5 A2 2 0 0 1 19 19.5 H5 A2 2 0 0 1 3 17.5 V6.5 A2 2 0 0 1 5 4.5 Z M3.5 16.5 L9 11 L14.5 16.5 M13 15 L15.5 12.5 L20.5 17.5 M17 9 A1.5 1.5 0 1 1 14 9 A1.5 1.5 0 1 1 17 9"
    })
    // The gear turns by one tooth when the pointer comes and back when it goes. One tooth further it looks the same,
    // so the turn always ends at 0, where the picture lies on whole pixels
    function turn(there) {
        const at = rotation, tooth = 45
        turning.from = there ? (at > 0 ? at - tooth : at || -tooth) : (at < 0 ? at + tooth : at || tooth)
        turning.restart()
    }
    NumberAnimation { id: turning; target: icon; property: "rotation"; to: 0; duration: 260; easing.type: Easing.OutCubic }
    readonly property string ink: String(Qt.rgba(color.r, color.g, color.b, 1))
    source: !paths[name] ? "" : "data:image/svg+xml;utf8," + encodeURIComponent(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="' + paths[name] + '" fill="' + (filled ? ink : "none")
        + '" stroke="' + ink + '" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>')
}
