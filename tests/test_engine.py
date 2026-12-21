import json
import os
import re
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QRect, QRectF
from PySide6.QtGui import QColor, QImage

from iumkit import hotkey, palette, registry, theme
from iumkit import i18n as i18n_module
from iumkit.i18n import I18n
from iumkit.manifest import Manifest, ManifestError, engine_fits
from iumkit.module import Module
from iumkit.store import Settings, read_json, write_json
from iumkit.window import OverlayWindow


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("IUM_HOME", str(tmp_path / "ium"))
    QCoreApplication.instance() or QCoreApplication([])
    return tmp_path


@pytest.mark.parametrize("wanted, engine, fits", [("0.1.0", "0.1.0", True), ("0.1.0", "0.1.9", True), ("0.1.5", "0.1.2", False), ("0.1.0", "0.2.0", False),
                                                  ("1.2.0", "1.9.0", True), ("1.2.0", "2.0.0", False), ("0.9.0", "1.0.0", False)])
def test_engine_versions(wanted, engine, fits):
    assert engine_fits(wanted, engine) is fits


def test_manifest(tmp_path):
    file = tmp_path / "module.json"
    good = {"id": "demo", "name": "Demo", "version": "1.0.0", "engine": "0.1.0", "commands": ["show"]}
    write_json(file, good)
    assert Manifest.load(file).name == "Demo"
    for change in ({"id": "../x"}, {"version": "x"}, {"commands": []}, {"name": ""}):
        write_json(file, {**good, **change})
        with pytest.raises(ManifestError):
            Manifest.load(file)


def test_manifest_bar_pieces_and_entry(tmp_path):
    file = tmp_path / "module.json"
    piece = {"id": "rings", "qml": "qml/BarRings.qml", "capsule": "right", "order": 20}
    good = {"id": "demo", "name": "Demo", "version": "1.0.0", "engine": "0.2.1", "entry": "demo.main:Demo", "bar": [piece, {"id": "button", "qml": "qml/BarButton.qml"}]}
    write_json(file, good)
    manifest = Manifest.load(file)
    assert manifest.entry == "demo.main:Demo"
    assert [(p.id, p.capsule, p.order) for p in manifest.bar] == [("rings", "right", 20), ("button", "right", 50)]
    write_json(file, {k: v for k, v in good.items() if k not in ("entry", "bar")})
    assert Manifest.load(file).bar == () and Manifest.load(file).entry == ""
    bad_pieces = [{"qml": "../x.qml"}, {"qml": "/etc/x.qml"}, {"qml": "C:/x.qml"}, {"qml": "qml\\x.qml"}, {"qml": "qml/x.js"}, {"capsule": "top"},
                  {"order": True}, {"order": 1000}, {"order": "5"}, {"id": "Rings"}]
    for change in [{"bar": [{**piece, **bad}]} for bad in bad_pieces] + [{"bar": [piece, piece]}, {"bar": {}}, {"bar": ["x"]}, {"entry": "demo"}, {"entry": "demo.main:"}]:
        write_json(file, {**good, **change})
        with pytest.raises(ManifestError):
            Manifest.load(file)


def test_registry_forgets_removed_programs(tmp_path):
    program = tmp_path / "demo.exe"
    program.write_text("")
    for name in ("demo", "other"):
        registry.register(Manifest(name, name.title(), "1.0.0", "0.1.0", entry=f"{name}.main:Module"), str(program))
    assert [(m["id"], m["entry"]) for m in registry.siblings("demo")] == [("other", "other.main:Module")]
    program.unlink()
    assert registry.installed() == []


def test_module_inside_a_host(tmp_path):
    """No tray icon of its own, the host's colours, and the bar piece's place reaches area() while the command runs."""
    folder = tmp_path / "demo"
    (folder / "lang").mkdir(parents=True)
    write_json(folder / "lang" / "en.json", {})

    class Demo(Module):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.seen = []

        def context(self):
            return {"data": "own"}

        def handle(self, command):
            self.seen.append((command, self.anchor))

    class Host:
        theme = theme.Theme()

    host = Host()
    demo = Demo(None, Manifest("demo", "Demo", "1.0.0", "0.2.1", icon="icon.png"), folder, host=host)
    assert demo.tray is None and demo.theme is host.theme and demo.system.hosted and not demo._trims  # the process is shared
    context = demo.piece_context()
    assert context["data"] == "own" and context["module"] is demo.link and context["theme"] is host.theme
    assert demo.link.name == "Demo" and demo.link.icon.toLocalFile().endswith("icon.png")
    demo.link.open("show", 10.4, 0.0, 36.0, 28.2)
    (command, anchor), = demo.seen
    assert command == "show" and QRectF(anchor).contains(QRectF(10.4, 0.0, 36.0, 28.2)) and demo.anchor is None
    demo.stop()


def test_quick_presses_are_not_lost(tmp_path):
    """Only the click that closed the window as an outside click is ignored; a press while it closes opens it again afterwards."""
    folder = tmp_path / "demo"
    (folder / "lang").mkdir(parents=True)
    write_json(folder / "lang" / "en.json", {})

    class Root:
        active = True

        def property(self, name):
            return self.active if name == "active" else None

    class Window:
        def __init__(self):
            self.visible, self.outside_at, self.root_item, self.seen, self.keep_open = False, float("-inf"), Root(), [], False

        clicked_outside = OverlayWindow.clicked_outside  # the real code, on this stand-in
        _active = OverlayWindow._active

        def isVisible(self):  # the same name as the real window's
            return self.visible

        def root(self):
            return self.root_item

        def call(self, method):
            self.seen.append(method)
            if method in ("dismiss", "focusLost") and self.root_item.active:
                self.root_item.active = False  # the closing animation starts

        def open(self, area=None, **properties):
            self.seen.append(("open", area))
            self.visible, self.root_item.active = True, True
            return True

        def withdraw(self):
            self.visible = False

        def unload(self):
            self.visible = False

    class Host:
        theme = theme.Theme()

    demo = Module(None, Manifest("demo", "Demo", "1.0.0", "0.2.1"), folder, host=Host())
    demo.area = lambda command: (demo.anchor, {})
    window = demo.window = Window()
    demo.handle("show")
    assert window.seen == [("open", None)]
    piece = QRect(1500, 0, 60, 28)
    window.clicked_outside()  # a click on a bar piece closes it as a click outside...
    demo.open_at("show", piece)  # ...and the same click reaches the piece: ignored once
    window.clicked_outside()  # the next quick click comes while it is still closing: not a closing click
    demo.open_at("show", piece)
    assert window.seen == [("open", None), "focusLost", "focusLost"]
    demo.closed()  # the closing animation has ended
    wait = time.monotonic() + 2
    while len(window.seen) < 4 and time.monotonic() < wait:
        QCoreApplication.processEvents()
    assert window.seen[-1] == ("open", piece)  # opened again, under the piece
    demo.handle("show")  # a key press while it is open closes it
    assert window.seen[-1] == "dismiss"
    demo.stop()


def test_settings_keep_types_and_survive_damage(tmp_path):
    file = tmp_path / "settings.json"
    settings = Settings(file, {"on": False, "count": 3, "list": []})
    settings.write("count", 5.0)  # QML sends every number as a float
    assert Settings(file, {"on": False, "count": 3, "list": []}).get("count") == 5
    with pytest.raises(TypeError):
        settings.set("on", "yes")
    with pytest.raises(KeyError):
        settings.set("unknown", 1)
    file.write_text('{"on": "broken", "count": 7}')
    again = Settings(file, {"on": False, "count": 3, "list": []})
    assert (again.get("on"), again.get("count")) == (False, 7)
    file.write_text("{half")
    assert read_json(file, {}) == {}
    assert (tmp_path / "settings.json.broken").exists()


def test_languages(tmp_path):
    write_json(tmp_path / "en.json", {"_name": "English", "a": "Hello {who}", "b": "Only here"})
    write_json(tmp_path / "tr.json", {"_name": "Türkçe", "a": "Merhaba {who}"})
    i18n = I18n(tmp_path, "tr")
    assert i18n.text("a", who="X") == "Merhaba X"
    assert i18n.text("b") == "Only here"
    i18n.use("xx")
    assert i18n.language in ("en", "tr")


def test_palette_is_readable():
    for color in [(200, 30, 40), (20, 160, 90), (30, 60, 220), (240, 220, 30), (128, 128, 128), (0, 0, 0), (255, 255, 255)]:
        theme = palette.from_pixels([color] * 100)
        rgb = {key: tuple(bytes.fromhex(value[1:])) for key, value in theme.items()}
        assert set(theme) == set(palette.KEYS)
        assert palette.contrast(rgb["text"], rgb["base"]) >= 7
        assert palette.contrast(rgb["accent"], rgb["base"]) >= 7
        assert palette.contrast(rgb["muted"], rgb["surface"]) >= 4.5


@pytest.mark.parametrize("text, result", [("ctrl+alt+w", (3, 0x57)), ("win+space", (8, 0x20)), ("ctrl+shift+f12", (6, 0x7B)), ("w", None), ("shift+w", None),
                                          ("ctrl+?", None), ("ctrl+ctrl+a", None), ("ctrl+ı", None), ("", None)])
def test_hotkeys(text, result):
    assert hotkey.parse(text) == result


def test_one_copy_takes_commands(home):
    """The second start hands its command over and leaves."""
    program = home / "demo.py"
    program.write_text(textwrap.dedent("""
        import sys
        from iumkit import __version__, app
        from iumkit.manifest import Manifest
        seen = []
        def start(qt, instance):
            return lambda command: (seen.append(command), print(command, flush=True))
        sys.exit(app.run(Manifest("demo", "Demo", "1.0.0", __version__, commands=("show", "next")), start))
    """))
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    first = subprocess.Popen([sys.executable, str(program)], env=env, stdout=subprocess.PIPE, text=True)
    assert first.stdout.readline() == "show\n"
    for _ in range(3):
        assert subprocess.run([sys.executable, str(program), "--next"], check=False, env=env, timeout=20).returncode == 0
        assert first.stdout.readline() == "next\n"
    subprocess.run([sys.executable, str(program), "--quit"], check=True, env=env, timeout=20)
    assert first.wait(10) == 0
    assert json.loads((home / "ium" / "modules" / "demo.json").read_text())["name"] == "Demo"


def test_every_engine_text_exists_in_every_language():
    folder = Path(i18n_module.__file__).parent
    languages = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (folder / "lang").glob("*.json")}
    used = {k for f in (folder / "qml").rglob("*.qml") for k in re.findall(r"\.t\.(\w+)", f.read_text(encoding="utf-8"))} | {"settings", "tray_quit", "still_here"}
    for name, texts in languages.items():
        assert used <= set(texts) and set(texts) == set(languages["en"]), name


def test_colours_of_a_wallpaper_changed_elsewhere(tmp_path, monkeypatch):
    image = QImage(64, 36, QImage.Format.Format_RGB32)
    image.fill(QColor(200, 30, 40))
    image.save(str(tmp_path / "red.png"))
    monkeypatch.setattr(theme, "current_wallpaper", lambda: str(tmp_path / "red.png"))
    first, second = theme.Theme(), theme.Theme()
    before = dict(first.colors)
    first.follow_wallpaper()
    end = time.monotonic() + 5
    while (first.colors == before or second.colors == before) and time.monotonic() < end:
        QCoreApplication.processEvents()
    assert first.colors == second.colors != before
    second.follow_wallpaper()
    assert second._sampling is None  # already done by the other one


def test_a_module_finds_its_neighbour_only_through_a_host_that_offers_it(tmp_path):
    folder = tmp_path / "demo"
    (folder / "lang").mkdir(parents=True)
    (folder / "lang" / "en.json").write_text("{}", encoding="utf-8")

    class Old:
        theme = theme.Theme()

    class New(Old):
        def neighbour(self, module_id):
            return {"other": "the other module", "demo": "itself"}.get(module_id)

    alone = Module(None, Manifest("demo", "Demo", "1.0.0", "0.2.2"), folder, host=Old())
    hosted = Module(None, Manifest("demo", "Demo", "1.0.0", "0.2.2"), folder, host=New())
    assert alone.neighbour("other") is None
    assert hosted.neighbour("other") == "the other module" and hosted.neighbour("missing") is None
    assert hosted.neighbour("demo") is None  # not itself
    alone.stop()
    hosted.stop()
