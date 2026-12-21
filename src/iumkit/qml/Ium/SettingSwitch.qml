import QtQuick

// A line with a switch. With `key` it reads and writes that setting of the module by itself.
Item {
    id: line
    property string key: ""
    property string text: ""
    property string hint: ""
    property bool on: key ? settings.values[key] === true : false
    signal toggled(bool on)
    width: parent ? parent.width : 0
    height: Math.max(26, words.height)
    opacity: enabled ? 1 : 0.5
    Column {
        id: words
        anchors { left: parent.left; right: sw.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
        spacing: 2
        Label { width: parent.width; wrapMode: Text.Wrap; text: line.text }
        Label { width: parent.width; wrapMode: Text.Wrap; dim: true; visible: text !== ""; text: line.hint }
    }
    Switch {
        id: sw
        objectName: line.key ? "switch " + line.key : ""
        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
        on: line.on
        onToggled: on => { if (line.key) settings.write(line.key, on); line.toggled(on) }
    }
}
