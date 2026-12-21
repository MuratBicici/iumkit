import QtQuick

// How updates are handled, and what is there. With one entry (a module on its own) its state is told in words;
// with several (a host) there is a line for each one that needs a word.
SettingsGroup {
    id: up
    property var updates: null
    readonly property var t: i18n.t
    readonly property var entries: updates ? updates.entries : []
    readonly property bool single: entries.length === 1
    readonly property var busy: entries.filter(e => ["available", "loading", "ready", "setup", "host", "failed"].indexOf(e.state) >= 0)
    readonly property var lines: single ? entries : busy
    title: t.updates

    function words(e) {
        if (e.checking) return t.update_checking
        return (t["update_" + e.state] || e.state).replace("{version}", e.latest).replace("{host}", system.name).replace("{part}", Math.round(e.progress * 100))
    }
    function verb(e) {
        return { available: t.update_install, ready: t.update_now, setup: t.update_run_setup, failed: e.latest ? t.update_retry : "" }[e.state] || ""
    }
    function note(e) { return e.notes ? (e.notes[i18n.language] || e.notes.en || "") : "" }
    function whole() {
        const each = s => entries.length > 0 && entries.every(e => e.state === s)
        return updates.working ? t.update_checking : each("source") ? t.update_source : each("unpublished") ? t.update_unpublished
             : entries.some(e => e.state === "unchecked") ? t.update_unchecked : busy.length ? "" : t.update_current
    }

    SettingChoice {
        value: up.updates ? up.updates.mode : ""; onChosen: v => up.updates.setMode(v)
        options: ["auto", "ask", "off"].map(m => ({ id: m, name: up.t["updates_" + m] }))
        hint: up.updates ? up.t["updates_" + up.updates.mode + "_hint"] : ""
    }
    Repeater {
        model: up.lines
        Column {
            id: line
            required property var modelData
            objectName: "update " + modelData.id
            width: parent.width; spacing: 6
            Item {
                width: parent.width; height: 34
                Column {
                    anchors { left: parent.left; right: act.visible ? act.left : parent.right; rightMargin: act.visible ? 10 : 0; verticalCenter: parent.verticalCenter }
                    Label { width: parent.width; elide: Text.ElideRight; text: line.modelData.name + " " + line.modelData.version }
                    Label { width: parent.width; elide: Text.ElideRight; dim: true; text: up.words(line.modelData); color: line.modelData.state === "failed" ? theme.colors.accent2 : theme.colors.muted }
                }
                Pill {
                    id: act
                    objectName: "install " + line.modelData.id
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    visible: text !== ""; implicitHeight: 30; side: 13; strong: line.modelData.state === "available"
                    text: up.verb(line.modelData); onClicked: up.updates.install(line.modelData.id)
                }
            }
            Rectangle {
                visible: line.modelData.state === "loading"; width: parent.width; height: 4; radius: 2; color: theme.colors.hover
                Rectangle { height: 4; radius: 2; width: parent.width * line.modelData.progress; color: theme.colors.accent }
            }
            Label { visible: text !== "" && line.modelData.latest !== ""; dim: true; width: parent.width; wrapMode: Text.Wrap; maximumLineCount: 5; elide: Text.ElideRight; text: up.note(line.modelData) }
        }
    }
    Label { objectName: "updateWords"; visible: !up.single && text !== ""; width: parent.width; wrapMode: Text.Wrap; text: up.updates ? up.whole() : "" }
    Flow {
        width: parent.width; spacing: 8
        Pill { objectName: "checkUpdates"; implicitHeight: 32; side: 14; enabled: up.updates !== null && !up.updates.working; text: up.t.update_check; onClicked: up.updates.check() }
        Pill {
            objectName: "updateAll"; implicitHeight: 32; side: 14; strong: true; text: up.t.update_all; onClicked: up.updates.installAll()
            visible: !up.single && up.entries.filter(e => e.state === "available").length > 1
        }
        Pill { implicitHeight: 32; side: 14; visible: up.single && up.entries[0].latest !== ""; text: up.t.update_page; onClicked: up.updates.page(up.entries[0].id) }
    }
    Label {
        dim: true; visible: up.updates !== null && up.updates.checked > 0; width: parent.width; elide: Text.ElideRight
        text: up.updates && up.updates.checked > 0 ? up.t.update_last.replace("{when}", new Date(up.updates.checked).toLocaleString(Qt.locale(i18n.language), "d MMMM, HH:mm")) : ""
    }
}
