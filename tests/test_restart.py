"""'Use it now' with the window open: the program must end cleanly although the button goes away with its window, and come back."""

import json
import os
import subprocess
import sys
import textwrap

import pytest

QML = """
import QtQuick
Item {
    id: root
    property bool active: false
    property string panel: ""
    function prepare() { active = true }
    function dismiss() { active = false; root.parent.Window.window.close() }
    function focusLost() {}
    MouseArea { anchors.fill: parent; onClicked: system.leave() }
}
"""
SCRIPT = """
import json, sys
from pathlib import Path
from PySide6.QtCore import QPoint, Qt, QTimer, Slot
from PySide6.QtTest import QTest
import iumkit.hotkey, iumkit.outside
iumkit.hotkey.Hotkey.use = lambda self, text: None
iumkit.outside.OutsideClicks.start = lambda self: None
from iumkit import app, module
started = []
app.subprocess.Popen = lambda command, **more: started.append(command)

class System(module.System):
    @Slot()
    def leave(self): made[0].renew("demo", True)

module.System = System
made, seen = [], {}

class Demo(module.Module):
    def __init__(self, *args, **more):
        super().__init__(*args, **more)
        made.append(self)
        QTimer.singleShot(400, self.act)
    def act(self):
        if sys.argv[1] == "open":
            self.handle("show")
            seen["waits"] = self.renew("demo", False)  # not under the user's hands
            QTimer.singleShot(400, self.click)  # once the window has its size
        else:
            seen["waits"] = self.renew("demo", False)

    def click(self):
        QTest.mouseClick(self.window.view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(50, 50))

sys.argv.append("--wait")
code = module.run(Demo, Path(sys.argv[2]))
print(json.dumps({"code": code, "started": [c[-1] for c in started], **seen}))
"""


@pytest.mark.parametrize(("how", "command", "waits"), [("open", "--settings", False), ("closed", "--wait", True)])
def test_a_new_version_takes_over(tmp_path, how, command, waits):
    folder = tmp_path / "demo"
    (folder / "qml").mkdir(parents=True)
    (folder / "lang").mkdir()
    (folder / "lang" / "en.json").write_text("{}")
    (folder / "qml" / "Main.qml").write_text(QML)
    (folder / "module.json").write_text(json.dumps({"id": "demo", "name": "Demo", "version": "1.0.0", "engine": "0.3.0", "commands": ["show", "settings"]}))
    script = tmp_path / "offscreen.py"
    script.write_text(textwrap.dedent(SCRIPT), encoding="utf-8")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "IUM_HOME": str(tmp_path / "ium"), "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, str(script), how, str(folder)], env=env, capture_output=True, text=True, encoding="utf-8", timeout=20, check=False)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.strip().splitlines()[-1]) == {"code": 0, "started": [command], "waits": waits}
