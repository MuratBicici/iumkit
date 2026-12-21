"""The way from single modules to Corium: when it is offered, that it is offered once, and what happens after a yes."""

import json
import os
import subprocess
import sys
import textwrap
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication

from iumkit import __version__, offer, registry, updates
from iumkit.family import Family
from iumkit.manifest import Manifest


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("IUM_HOME", str(tmp_path / "ium"))
    QCoreApplication.instance() or QCoreApplication([])


def there(module_id, entry=True, **more):
    registry.register(Manifest(module_id, module_id.capitalize(), "1.0.0", __version__, entry="a.b:C" if entry else ""), sys.executable, **more)


def make(packed=True):
    return offer.HostOffer("kalendium", "Kalendium", Family(), {}, lambda: packed)


def test_only_somebody_with_two_modules_and_no_corium_is_asked():
    there("kalendium")
    one = make()
    assert not one.available
    there("framium", entry=False)  # stays a program of its own in any case
    assert not one.available
    there("vitalium")
    assert one.available and one.names == "Kalendium, Vitalium"
    assert not make(packed=False).available  # from source
    there("corium", entry=False)
    assert not one.available


def test_asked_is_asked_for_the_whole_family(monkeypatch):
    there("kalendium")
    there("vitalium")
    shown = []
    monkeypatch.setattr(offer.HostOffer, "_show", lambda self: shown.append(self._id))
    make().ask()
    assert Family().get("host_offered") is True
    again = make()
    again.look()
    again.ask()
    assert shown == ["kalendium"] and again.available  # the line in the settings stays


def test_after_a_yes_the_installer_runs_and_says_where_corium_is(tmp_path, monkeypatch):
    release = {"version": "0.3.0", "setup": {"name": "Corium-0.3.0-setup.exe", "size": 5, "sha256": "0" * 64}}
    monkeypatch.setattr(updates, "find", lambda repository, module_id: release if (repository, module_id) == ("MuratBicici/Corium", "corium") else None)
    monkeypatch.setattr(updates, "get", lambda *_: tmp_path / "setup.exe")
    (tmp_path / "setup.exe").write_bytes(b"x")
    ran, told = [], []

    def run(command, check):
        ran.append(command)
        there("corium", entry=False)
        return SimpleNamespace(returncode=0)

    assert offer.install_host(lambda part: None, told.append, run) == sys.executable
    assert ran == [[str(tmp_path / "setup.exe"), *updates.SILENT]] and told == [offer.INSTALLING]
    assert not (tmp_path / "setup.exe").exists()
    with pytest.raises(updates.UpdateError):
        offer.install_host(lambda part: None, told.append, lambda *_a, **_k: SimpleNamespace(returncode=2))  # the user stopped it
    release["setup"] = None
    assert offer.install_host(lambda part: None) == ""


def test_a_module_that_belongs_to_a_host_is_marked():
    there("vitalium", host="corium")
    mark = registry._mark("vitalium")
    assert mark.read_text() == "corium" and registry.installed()[0]["host"] == "corium"
    there("vitalium")  # its own installer again
    assert not mark.exists() and registry.installed()[0]["host"] == ""


def test_the_card(tmp_path):
    script = tmp_path / "card.py"
    script.write_text(textwrap.dedent("""
        import json, sys, time
        from pathlib import Path
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtQuick import QQuickWindow  # noqa: F401  (the window comes as one of these only then)
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        app = QApplication([])
        import iumkit
        from iumkit import offer, registry
        from iumkit.i18n import I18n
        from iumkit.manifest import Manifest
        from iumkit.theme import Theme
        for name in ("Kalendium", "Vitalium", "Questium"):
            registry.register(Manifest(name.lower(), name, "1.0.0", iumkit.__version__, entry="a.b:C"), sys.executable)
        (Path(sys.argv[1]) / "lang").mkdir()
        (Path(sys.argv[1]) / "lang" / "en.json").write_text("{}")
        theme, words = Theme(), I18n(Path(sys.argv[1]) / "lang", sys.argv[2])
        theme.choose("mode", sys.argv[3])
        import logging
        said = []
        logging.getLogger("ium.offer").addHandler(type("H", (logging.Handler,), {"emit": lambda self, r: said.append(r.getMessage())})())
        started = []
        def work(progress, told, run=None):
            progress(0.4); time.sleep(0.5)
            told("installing"); time.sleep(0.3)
            return "" if len(started) == 0 else "Corium.exe"
        offer.install_host = work
        offer.subprocess.Popen = lambda command, **more: started.append(command)
        card = offer.HostOffer("kalendium", "Kalendium", theme.family, {"theme": theme, "i18n": words}, lambda: True)
        def events(seconds):
            end = time.monotonic() + seconds
            while time.monotonic() < end: app.processEvents()
        def tree(item):
            yield item
            for child in item.childItems(): yield from tree(child)
        named = lambda name: [i for i in tree(card.window.contentItem()) if i.objectName() == name and i.isVisible()]
        def click(name):
            item = named(name)[0]
            QTest.mouseClick(card.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint())
        shots = Path(sys.argv[4]) if len(sys.argv) > 4 else None
        def shot(name):
            if shots: card.window.grabWindow().save(str(shots / f"offer-{name}-{sys.argv[3]}.png"))
        card.look(); events(1.6); shot("asks")
        result = {"words": named("offerWords")[0].property("text")}
        click("offerGo"); events(0.3); shot("loading")
        states = [card.state]
        events(0.4); states.append(card.state)
        events(0.6); states.append(card.state); shot("unpublished")
        click("offerStay"); events(0.5)
        result |= {"states": states, "closed": card.window is None, "asked": theme.family.get("host_offered")}
        started.append("ready"); card.start(); events(1.2)  # from the line in the settings
        print(json.dumps({**result, "said": [s for s in said if "QML" in s or "card" in s], "started": started[1:]}))
    """), encoding="utf-8")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QPA_FONTDIR": "C:/Windows/Fonts", "PYTHONUTF8": "1"}
    shots = [os.environ["IUM_SHOTS"]] if os.environ.get("IUM_SHOTS") else []
    done = subprocess.run([sys.executable, str(script), str(tmp_path), os.environ.get("IUM_LANG", "en"), os.environ.get("IUM_MODE", "dark"), *shots], env=env, capture_output=True, text=True,
                          encoding="utf-8", timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result["said"] == [] and result["closed"] and result["asked"]
    if "IUM_LANG" not in os.environ:
        assert result["words"].startswith("Kalendium, Questium, Vitalium: Corium runs them all")
    assert result["states"] == ["loading", "installing", "unpublished"] and result["started"] == [["Corium.exe", "--show", "--beside"]]
