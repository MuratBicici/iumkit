"""The family's settings button: the gear is the same in all eight directions, and it lies in the middle of its button at every scale."""

import json
import os
import re
import subprocess
import sys
import textwrap
from math import cos, hypot, pi, sin
from pathlib import Path

import pytest

import iumkit

ICON = (Path(iumkit.__file__).parent / "qml" / "Ium" / "Icon.qml").read_text(encoding="utf-8")


def test_the_gear_is_the_same_after_every_tooth():
    path = re.search(r'settings: "([^"]+)"', ICON).group(1)
    rim = path[: path.index("Z")]
    points = [(float(x) - 12, float(y) - 12) for x, y in re.findall(r"([\d.]+) ([\d.]+)(?= [LAZ]|$| ?$)", rim)]
    points = points[:-1] if hypot(points[0][0] - points[-1][0], points[0][1] - points[-1][1]) < 0.01 else points
    assert len(points) == 32  # four corners a tooth
    turned = [(x * cos(pi / 4) - y * sin(pi / 4), x * sin(pi / 4) + y * cos(pi / 4)) for x, y in points]
    for x, y in turned + [(-x, y) for x, y in points]:
        assert min(hypot(x - a, y - b) for a, b in points) < 0.002


SCRIPT = """
    import json, sys, time
    from pathlib import Path
    from PySide6.QtCore import QObject, QPoint, QPointF, QUrl
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtTest import QTest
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
        Rectangle {
            width: 300; height: 100; color: "black"
            Pill { objectName: "b26"; icon: "settings"; implicitHeight: 26; x: 10; y: 20 }
            Pill { objectName: "b28"; icon: "settings"; implicitHeight: 28; x: 60; y: 21 }
            Pill { objectName: "b32"; icon: "settings"; implicitHeight: 32; x: 110; y: 23 }
            Pill { objectName: "b34"; icon: "settings"; implicitHeight: 34; x: 161; y: 20 }
            Pill { objectName: "b36"; icon: "settings"; x: 211; y: 21 }
        }''', QUrl())
    page = component.create()
    window = QQuickWindow(); window.resize(300, 100); page.setParentItem(window.contentItem()); window.show()
    def events(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end: app.processEvents()
    ratio = window.devicePixelRatio()
    def sign(button): return next(i for i in button.findChildren(QObject) if i.property("painted") is not None)
    QTest.mouseMove(window, QPoint(2, 2)); events(0.4)
    result = {"off": {}}
    buttons = [i for i in page.childItems()]
    for button in buttons:
        icon = sign(button); a = button.mapToScene(QPointF(button.width() / 2, button.height() / 2)); b = icon.mapToScene(QPointF(icon.width() / 2, icon.height() / 2))
        at = icon.mapToScene(QPointF(0, 0))
        result["off"][button.objectName()] = [abs(a.x() - b.x()) * ratio, abs(a.y() - b.y()) * ratio, at.x() * ratio % 1, at.y() * ratio % 1, icon.width() * ratio]
    button = buttons[2]; icon = sign(button); middle = button.mapToScene(QPointF(16, 16)).toPoint(); round_ = button.property("radius")
    QTest.mouseMove(window, middle); events(0.08); turning = icon.rotation(); events(0.6)
    result["there"] = [turning, icon.rotation(), button.property("radius") / round_]
    QTest.mouseMove(window, QPoint(2, 2)); events(0.08); turning = icon.rotation(); events(0.6)
    result["gone"] = [turning, icon.rotation(), button.property("radius") / round_]
    result["warnings"] = warnings
    print(json.dumps(result))
"""


@pytest.mark.parametrize("scale", ["1", "1.25", "1.5", "1.75", "2"])
def test_the_gear_lies_in_the_middle_and_turns_by_a_tooth(tmp_path, scale):
    script = tmp_path / "offscreen.py"
    script.write_text(textwrap.dedent(SCRIPT), encoding="utf-8")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_SCALE_FACTOR": scale, "IUM_HOME": str(tmp_path)}
    done = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result["warnings"] == []
    for name, (right, down, x, y, dots) in result["off"].items():
        whole = float(name[1:]) * float(scale) % 1 == 0
        assert max(right, down) <= (0.01 if whole else 0.5), (name, right, down)  # a button of 32.5 pixels has no middle to hit
        assert all(min(v, 1 - v) < 0.01 for v in (x, y)) and abs(dots - 18 * float(scale)) <= 1, (name, x, y, dots)
    assert -45 < result["there"][0] < 0 and result["there"][1] == 0 and result["there"][2] < 0.7  # squarer under the pointer
    assert 0 < result["gone"][0] < 45 and result["gone"][1] == 0 and result["gone"][2] == 1
