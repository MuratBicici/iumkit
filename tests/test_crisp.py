"""Pictures on whole screen pixels, and the marks of a list that scrolls."""

import json
import os
import subprocess
import sys
import textwrap

SCRIPT = """
    import json, sys, time
    from pathlib import Path
    from PySide6.QtCore import QObject, QPointF, QUrl
    from PySide6.QtWidgets import QApplication
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    from PySide6.QtQuick import QQuickWindow
    app = QApplication([])
    import iumkit
    from iumkit.theme import Theme
    theme = Theme()
    engine = QQmlEngine()
    warnings = []
    engine.warnings.connect(lambda found: warnings.extend(w.toString() for w in found))
    engine.addImportPath(str(Path(iumkit.__file__).parent / "qml"))
    engine.rootContext().setContextProperty("theme", theme)
    component = QQmlComponent(engine)
    component.setData(b'''
        import QtQuick
        import Ium
        Item {
            width: 200; height: 200
            Item { objectName: "moved"; x: 7.3; y: 5; Icon { objectName: "icon"; name: "close"; size: 17; x: 1; y: 2 } }
            Item { objectName: "small"; x: 20; y: 60; width: 20; height: 20; scale: 0.9; Icon { objectName: "scaled"; name: "close"; size: 18 } }
            Flickable { id: flick; objectName: "flick"; x: 10; y: 100; width: 100; height: 60; contentHeight: 200; Item { width: 1; height: 200 } }
            Edges { flick: flick }
        }''', QUrl())
    page = component.create()
    window = QQuickWindow(); window.resize(200, 200); page.setParentItem(window.contentItem()); window.show()
    def events(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end: app.processEvents()
    find = lambda name: next(i for i in page.findChildren(QObject) if i.objectName() == name)
    ratio = window.devicePixelRatio()
    def place(name):
        item = find(name); at = item.mapToScene(QPointF(0, 0))
        return [round(at.x() * ratio, 3), round(at.y() * ratio, 3), round(item.width() * ratio, 3)]
    result = {"ratio": ratio}
    events(0.2); result["first"] = place("icon")
    find("moved").setProperty("x", 9.6); events(0.1); result["moved"] = place("icon"); result["scaled"] = place("scaled")
    marks = lambda: [find(n).property("visible") for n in ("moreAbove", "moreBelow")]
    result["top"] = marks()
    find("flick").setProperty("contentY", 70); events(0.4); result["middle"] = marks()
    find("flick").setProperty("contentY", 140); events(0.4); result["end"] = marks()
    find("flick").setProperty("contentY", 0); find("flick").setProperty("contentHeight", 60); events(0.4); result["short"] = marks()
    icon = find("icon"); shown = [icon.property("painted")]
    icon.setProperty("name", "plus"); shown.append(icon.property("painted")); events(0.2); shown.append(icon.property("painted"))  # another shape: never a gap
    icon.setProperty("source", QUrl()); events(0.1); shown.append(icon.property("painted")); result["painted"] = shown
    result["warnings"] = warnings
    print(json.dumps(result))
"""


def test_pictures_lie_on_whole_pixels_and_lists_show_that_they_go_on(tmp_path):
    script = tmp_path / "offscreen.py"
    script.write_text(textwrap.dedent(SCRIPT), encoding="utf-8")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_SCALE_FACTOR": "1.5", "IUM_HOME": str(tmp_path)}
    done = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result["warnings"] == [] and result["ratio"] == 1.5
    for place in (result["first"], result["moved"]):
        assert all(value == int(value) for value in place), place
    assert result["moved"][0] == 16  # (9.6 + 1) * 1.5 = 15.9
    assert result["scaled"][:2] == [31.5, 91.5]  # left alone while something around it is scaled
    assert result["painted"] == [True, True, True, False]
    assert (result["top"], result["middle"], result["end"], result["short"]) == ([False, True], [True, True], [True, False], [False, False])
