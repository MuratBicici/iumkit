import QtQuick

// What every module's settings have. A module on its own looks after the look and the updates; inside a host the host does.
Column {
    id: shared
    spacing: 14
    GeneralSettings { width: parent.width }
    Loader { width: parent.width; active: !system.hosted; visible: active; sourceComponent: AppearanceSettings { width: shared.width } }
    Loader { width: parent.width; active: !system.hosted && system.updates !== null; visible: active; sourceComponent: UpdateSettings { width: shared.width; updates: system.updates } }
    SettingsGroup {  // several modules without a host: the way to one, without asking
        id: way
        readonly property var offer: system.offer || null
        function words(text) { return offer ? text.replace("{host}", offer.host).replace("{names}", offer.names).replace("{part}", Math.round(offer.part * 100)) : "" }
        objectName: "hostOffer"
        width: parent.width; visible: offer !== null && offer.available; title: words(i18n.t.offer_title)
        Label { dim: true; width: parent.width; wrapMode: Text.Wrap; text: way.words(way.offer && way.offer.state ? i18n.t["offer_" + way.offer.state] : i18n.t.offer_hint) }
        Pill { objectName: "goToHost"; implicitHeight: 32; text: way.words(i18n.t.offer_go); onClicked: way.offer.start()
            visible: way.offer !== null && ["looking", "loading", "installing"].indexOf(way.offer.state) < 0 }
    }
    SettingsGroup {
        objectName: "hostNote"
        width: parent.width; visible: system.hosted && system.hostName !== ""
        Label { dim: true; width: parent.width; wrapMode: Text.Wrap; text: i18n.t.host_note.replace("{host}", system.hostName) }
        Pill { objectName: "openHost"; implicitHeight: 32; text: i18n.t.host_open.replace("{host}", system.hostName); onClicked: system.openHost() }
    }
    Label { x: 4; dim: true; text: system.name + " " + system.version }
}
