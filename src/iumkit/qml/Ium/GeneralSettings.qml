import QtQuick

// Shortcut, start with Windows and language: the same in every module
Column {
    id: page
    readonly property var t: i18n.t
    readonly property var c: theme.colors
    readonly property var v: settings.values
    property string note: ""
    spacing: 12

    Label { font.pixelSize: 13; color: page.c.accent; text: page.t.general }
    Item {
        width: parent.width; height: 36
        Label { text: page.t.shortcut; anchors.verticalCenter: parent.verticalCenter }
        Rectangle {
            id: keys
            objectName: "shortcut"
            property bool listening: activeFocus
            anchors.right: parent.right
            width: Math.max(140, keysText.implicitWidth + 30); height: 36; radius: 12; color: page.c.surface
            border { width: 1; color: listening ? page.c.accent : page.c.border }
            Label {
                id: keysText
                anchors.centerIn: parent
                text: keys.listening ? page.t.shortcut_press : page.v.shortcut ? page.v.shortcut.split("+").map(p => p.charAt(0).toUpperCase() + p.slice(1)).join(" + ") : page.t.shortcut_none
            }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { page.note = ""; keys.forceActiveFocus() } }
            Keys.onPressed: e => {
                e.accepted = true
                if (e.key === Qt.Key_Escape) { keys.focus = false; return }
                if (e.key === Qt.Key_Backspace || e.key === Qt.Key_Delete) { system.setShortcut(""); keys.focus = false; return }
                if ([Qt.Key_Control, Qt.Key_Alt, Qt.Key_AltGr, Qt.Key_Shift, Qt.Key_Meta].indexOf(e.key) >= 0) return
                const p = []
                if (e.modifiers & Qt.ControlModifier) p.push("ctrl")
                if (e.modifiers & Qt.AltModifier) p.push("alt")
                if (e.modifiers & Qt.ShiftModifier) p.push("shift")
                if (e.modifiers & Qt.MetaModifier) p.push("win")
                const named = { [Qt.Key_Space]: "space", [Qt.Key_Tab]: "tab", [Qt.Key_Return]: "enter", [Qt.Key_Home]: "home", [Qt.Key_End]: "end", [Qt.Key_Insert]: "insert", [Qt.Key_PageUp]: "pageup", [Qt.Key_PageDown]: "pagedown" }
                if (named[e.key]) p.push(named[e.key])
                else if (e.key >= Qt.Key_F1 && e.key <= Qt.Key_F12) p.push("f" + (e.key - Qt.Key_F1 + 1))
                else if (e.key >= 0x30 && e.key <= 0x5a) p.push(String.fromCharCode(e.key).toLowerCase())
                else p.push("?")
                page.note = system.setShortcut(p.join("+")) ? "" : page.t.shortcut_bad
                keys.focus = false
            }
        }
    }
    Label { dim: true; visible: text !== ""; width: parent.width; wrapMode: Text.Wrap; color: page.c.accent2; text: page.note || (system.shortcutTaken ? page.t.shortcut_taken : "") }
    Item {
        width: parent.width; height: 26
        visible: !system.hosted  // inside a host, the host starts with Windows
        Label { text: page.t.autostart; anchors.verticalCenter: parent.verticalCenter }
        Switch { anchors.right: parent.right; on: system.autostart; onToggled: on => system.setAutostart(on) }
    }
    Label { text: page.t.language }
    Flow {
        width: parent.width; spacing: 8
        Repeater {
            model: [{ id: "auto", name: page.t.language_auto }].concat(i18n.languages)
            Pill { required property var modelData; text: modelData.name; on: page.v.language === modelData.id; onClicked: settings.write("language", modelData.id) }
        }
    }
    Label { dim: true; text: system.name + " " + system.version }
}
