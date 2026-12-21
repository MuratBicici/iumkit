"""The look: light and dark, colours of one's own, and the shared settings page on Qt's offscreen platform."""

import json
import os
import subprocess
import sys
import textwrap

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QColor

from iumkit import palette
from iumkit.theme import HUES, Theme


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("IUM_HOME", str(tmp_path / "ium"))
    QCoreApplication.instance() or QCoreApplication([])


def contrast(one: str, other: str) -> float:
    def bright(name):
        parts = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in QColor(name).getRgbF()[:3]]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    high, low = sorted((bright(one), bright(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("hue", [*HUES, 60, 100, 210, 359])
def test_every_colour_is_readable_dark_and_light(hue):
    dark = palette.from_hue(hue)
    for colors in (dark, palette.light(dark)):
        assert set(colors) == set(palette.KEYS)
        for ground in ("base", "surface"):
            assert contrast(colors["text"], colors[ground]) >= 7, (hue, colors)
            assert contrast(colors["muted"], colors[ground]) >= 4.5, (hue, colors)
        assert contrast(colors["accent"], colors["base"]) >= 4.5, (hue, colors)  # words in the accent, and words on it
    assert QColor(dark["base"]).lightnessF() < 0.2 and QColor(palette.light(dark)["base"]).lightnessF() > 0.85


def test_choices_change_the_colours_and_the_wallpaper_is_remembered():
    theme = Theme()
    seen = []
    theme.changed.connect(lambda: seen.append(1))
    theme.publish(palette.from_hue(150), "wall.jpg")
    wall = dict(theme.colors)
    theme.choose("mode", "light")
    assert theme.light and theme.colors == palette.light(wall)
    theme.choose("hue", 28.0)  # JavaScript's numbers
    assert theme.dark == palette.from_hue(28)  # for what lies over pictures
    assert theme.source == "fixed" and theme.hue == 28 and theme.colors == palette.light(palette.from_hue(28))
    theme.publish(palette.from_hue(320), "other.jpg")  # a new wallpaper meanwhile: kept for later, not shown
    assert theme.colors == palette.light(palette.from_hue(28))
    assert Theme().colors == theme.colors  # another program shows the same
    theme.choose("mode", "dark")
    theme.choose("source", "wallpaper")
    assert theme.colors == palette.from_hue(320) and len(seen) == 5


SCRIPT = """
    import json, sys, time
    from pathlib import Path
    from PySide6.QtCore import QObject, QPointF, Qt, QUrl
    from PySide6.QtWidgets import QApplication
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtTest import QTest
    app = QApplication([])
    import iumkit
    from iumkit import updates
    from iumkit.manifest import Manifest
    from iumkit.module import Module
    from iumkit.hotkey import Hotkey
    Hotkey.use = lambda self, text: None
    folder = Path(sys.argv[1])
    (folder / "lang").mkdir()
    (folder / "lang" / "en.json").write_text("{}")
    class Demo(Module):
        defaults = {"shortcut": "ctrl+alt+x", "on": True, "size": 2}
    class Host:
        manifest = Manifest("corium", "Corium", "1.0.0", "0.3.0")
        asked = 0
        def show_settings(self): Host.asked += 1
    Host.theme = iumkit.theme.Theme()
    module = Demo(app, Manifest("demo", "Demo", "1.2.3", "0.3.0"), folder, host=Host())
    if sys.argv[2] == "alone":  # no tray icon in a test: hosted, then told that it is alone
        module.system._hosted, module.system._host = False, None
        module.system._updates = updates.Updates(module.theme.family, module.update_subjects, lambda i, n: True)
    warnings = []
    engine = QQmlEngine()
    engine.warnings.connect(lambda found: warnings.extend(w.toString() for w in found))
    engine.addImportPath(str(Path(iumkit.__file__).parent / "qml"))
    for name, value in {"theme": module.theme, "i18n": module.i18n, "settings": module.settings, "system": module.system}.items():
        engine.rootContext().setContextProperty(name, value)
    component = QQmlComponent(engine)
    component.setData(b'''
        import QtQuick
        import Ium
        SettingsPage {
            property int backs: 0
            onBack: backs++
            width: 360; height: 500; settingsCorner: 9
            SettingsGroup { objectName: "own"; title: "Own"; SettingSwitch { key: "on"; text: "On" }
                            SettingChoice { key: "size"; text: "Size"; options: [1, 2, 5].map(n => ({ id: n, name: n + "" })) } }
        }''', QUrl())
    page = component.create()
    window = QQuickWindow(); window.resize(360, 500); page.setParentItem(window.contentItem()); window.show()
    def events(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end: app.processEvents()
    def tree(item):
        yield item
        for child in item.childItems(): yield from tree(child)
    named = lambda name: [i for i in tree(page) if i.objectName() == name and i.isVisible()]
    scroll = named("settingsScroll")[0]
    def click(name):
        item = named(name)[0]
        y = item.mapToItem(scroll.property("contentItem"), QPointF(0, 0)).y()
        if name != "backButton":
            scroll.setProperty("contentY", max(0, min(scroll.property("contentHeight") - scroll.height(), y - 100)))
        events(0.05)
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint())
        events(0.25)
    events(0.2)
    result = {"corner": named("own")[0].property("corner"), "has": [n for n in ("autostart", "hostNote", "checkUpdates", "language en") if named(n)]}
    click("switch on"); click("size 5"); click("backButton")
    result["values"] = [module.settings.get("on"), module.settings.get("size"), page.property("backs")]
    family = module.theme.family
    if sys.argv[2] == "alone":
        click("choice light"); click("choice fixed"); click("hue 150"); click("choice ask")
        result["family"] = [family.get(k) for k in ("theme_mode", "theme_source", "theme_hue", "updates")]
        click("hueSlider")
        result["slider"] = family.get("theme_hue")
    else:
        click("openHost")
        result["asked"] = Host.asked
    result["warnings"] = warnings
    print(json.dumps(result))
    module.stop()
"""


def page(tmp_path, how: str) -> dict:
    script = tmp_path / "offscreen.py"
    script.write_text(textwrap.dedent(SCRIPT), encoding="utf-8")
    (tmp_path / "demo").mkdir()
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QPA_FONTDIR": "C:/Windows/Fonts"}
    done = subprocess.run([sys.executable, str(script), str(tmp_path / "demo"), how], env=env, capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_the_settings_page_of_a_module_on_its_own(tmp_path):
    result = page(tmp_path, "alone")
    assert result["warnings"] == [] and result["corner"] == 9
    assert result["has"] == ["autostart", "checkUpdates", "language en"]
    assert result["values"] == [False, 5, 1]
    assert result["family"] == ["light", "fixed", 150, "ask"] and 170 <= result["slider"] <= 190


def test_the_settings_page_inside_a_host_leads_to_the_host(tmp_path):
    result = page(tmp_path, "hosted")
    assert result["warnings"] == [] and result["has"] == ["hostNote", "language en"]
    assert result["values"] == [False, 5, 1] and result["asked"] == 1
