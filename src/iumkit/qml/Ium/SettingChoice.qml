import QtQuick

// A line with a few choices to pick one from. options: [{id, name}]. With `key` it reads and writes that setting by itself.
Column {
    id: line
    property string key: ""
    property string text: ""
    property string hint: ""
    property var options: []
    property var value: key ? settings.values[key] : undefined
    signal chosen(var value)
    width: parent ? parent.width : 0
    spacing: 8
    opacity: enabled ? 1 : 0.5
    Label { width: parent.width; wrapMode: Text.Wrap; visible: text !== ""; text: line.text }
    Flow {
        width: parent.width; spacing: 6
        Repeater {
            model: line.options
            Pill {
                required property var modelData
                objectName: (line.key || "choice") + " " + modelData.id
                implicitHeight: 32; side: 14
                text: modelData.name; on: line.value === modelData.id
                onClicked: { if (line.key) settings.write(line.key, modelData.id); line.chosen(modelData.id) }
            }
        }
    }
    Label { width: parent.width; wrapMode: Text.Wrap; dim: true; visible: text !== ""; text: line.hint }
}
