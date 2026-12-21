import QtQuick

// The look of the whole family: dark or light, and where its colours come from
SettingsGroup {
    id: look
    readonly property var t: i18n.t
    title: t.look
    SettingChoice {
        key: ""; value: theme.mode; onChosen: v => theme.choose("mode", v)
        options: ["dark", "light", "auto"].map(m => ({ id: m, name: look.t["mode_" + m] }))
    }
    SettingChoice {
        text: look.t.colours; value: theme.source; onChosen: v => theme.choose("source", v)
        options: ["wallpaper", "fixed"].map(m => ({ id: m, name: look.t["source_" + m] }))
    }
    Flow {
        objectName: "swatches"
        width: parent.width; spacing: 10; visible: theme.source === "fixed"
        Repeater {
            model: theme.swatches
            Rectangle {
                required property var modelData
                readonly property bool on: theme.hue === modelData.hue
                objectName: "hue " + modelData.hue
                width: 28; height: 28; radius: on ? 9 : 14; color: modelData.color
                border { width: on ? 2 : 0; color: theme.colors.text }
                Behavior on radius { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
                MouseArea { anchors { fill: parent; margins: -4 } cursorShape: Qt.PointingHandCursor; onClicked: theme.choose("hue", parent.modelData.hue) }
            }
        }
    }
    Item {  // any other colour
        id: hues
        objectName: "hueSlider"
        width: parent.width; height: 24; visible: theme.source === "fixed"
        function pick(x) { theme.choose("hue", Math.round(Math.max(0, Math.min(1, (x - 9) / (width - 18))) * 359)) }
        Rectangle {
            anchors.verticalCenter: parent.verticalCenter; width: parent.width; height: 10; radius: 5
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: Qt.hsla(0, 0.62, 0.66, 1) } GradientStop { position: 0.167; color: Qt.hsla(0.167, 0.62, 0.66, 1) }
                GradientStop { position: 0.333; color: Qt.hsla(0.333, 0.62, 0.66, 1) } GradientStop { position: 0.5; color: Qt.hsla(0.5, 0.62, 0.66, 1) }
                GradientStop { position: 0.667; color: Qt.hsla(0.667, 0.62, 0.66, 1) } GradientStop { position: 0.833; color: Qt.hsla(0.833, 0.62, 0.66, 1) }
                GradientStop { position: 1; color: Qt.hsla(0.999, 0.62, 0.66, 1) }
            }
        }
        Rectangle {
            visible: theme.hue >= 0; width: 18; height: 18; radius: 9; anchors.verticalCenter: parent.verticalCenter
            x: theme.hue / 359 * (parent.width - 18); color: theme.colors.accent; border { width: 3; color: theme.colors.text }
        }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; preventStealing: true; onPressed: e => hues.pick(e.x); onPositionChanged: e => { if (pressed) hues.pick(e.x) } }
    }
    Label { dim: true; width: parent.width; wrapMode: Text.Wrap; text: look.t.look_all }
}
