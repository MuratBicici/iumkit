import QtQuick

Text {
    property bool dim: false
    textFormat: Text.PlainText
    color: dim ? theme.colors.muted : theme.colors.text
    font { family: "Segoe UI Variable"; pixelSize: dim ? 12 : 14; weight: dim ? Font.Medium : Font.DemiBold }
}
