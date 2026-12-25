"""Starting with Windows. The registry and the Task Scheduler are pretended: nothing on this computer changes."""

import sys
import types
import xml.etree.ElementTree as ET
from typing import Self

import pytest

from iumkit import autostart

COMMAND = r'"C:\Users\Çağrı & Oğul\Programs\Corium\Corium.exe" --wait'
SID = "S-1-5-21-1-2-3-1001"
TASK = f"Corium-{SID}"
NS = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"
ON, OFF = bytes([2] + [0] * 11), bytes([3] + [0] * 11)


class Computer:
    """What Windows would remember."""

    def __init__(self) -> None:
        self.values: dict[str, dict] = {autostart.KEY: {}, autostart.APPROVED: {}}
        self.tasks: dict[str, str] = {}
        self.disabled: set[str] = set()
        self.refuses: OSError | None = None  # what the Task Scheduler says to a new task
        self.asked = 0

    run = property(lambda self: self.values[autostart.KEY])
    approved = property(lambda self: self.values[autostart.APPROVED])


class Key:
    def __init__(self, values: dict) -> None:
        self.values = values

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_error) -> None: ...


def registry(computer: Computer) -> types.ModuleType:
    def query(key: Key, name: str) -> tuple:
        if name not in key.values:
            raise FileNotFoundError(name)
        return key.values[name], 1

    def delete(key: Key, name: str) -> None:
        if key.values.pop(name, None) is None:
            raise FileNotFoundError(name)

    fake = types.ModuleType("winreg")
    fake.HKEY_CURRENT_USER, fake.KEY_SET_VALUE, fake.REG_SZ = 0, 2, 1
    fake.OpenKey = fake.CreateKey = lambda _root, path, *_access: Key(computer.values[path])
    fake.QueryValueEx, fake.DeleteValue = query, delete
    fake.SetValueEx = lambda key, name, _zero, _kind, value: key.values.update({name: value})
    return fake


def scheduler(computer: Computer) -> type:
    class Folder:
        def __enter__(self) -> Self:
            computer.asked += 1
            return self

        def __exit__(self, *_error) -> None: ...

        def enabled(self, name: str) -> bool:
            self._there(name)
            return name not in computer.disabled

        def delete(self, name: str) -> None:
            self._there(name)
            del computer.tasks[name]

        def register(self, name: str, xml: str, how: int) -> None:
            assert how == autostart.CREATE_OR_UPDATE
            if computer.refuses:
                raise computer.refuses
            computer.tasks[name] = xml

        def _there(self, name: str) -> None:
            if name not in computer.tasks:
                raise OSError(None, "not found", None, -2147024894)

    return Folder


@pytest.fixture
def computer(monkeypatch) -> Computer:
    monkeypatch.delenv("IUM_HOME", raising=False)
    found = Computer()
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "winreg", registry(found))
    monkeypatch.setattr(autostart, "_Folder", scheduler(found))
    monkeypatch.setattr(autostart, "_sid", lambda: SID)
    return found


def move(name: str = "Corium", command: str = COMMAND) -> bool:
    thread = autostart.move(name, command)
    if thread:
        thread.join(5)
    return thread is not None


def test_the_task_says_what_it_must():
    root = ET.fromstring(autostart.task_xml("Corium", COMMAND, SID).split("\n", 1)[1])  # Python will not take a text that claims UTF-16

    def text(path: str) -> str | None:
        return root.findtext("/".join(NS + part for part in path.split("/")))

    assert root.tag == NS + "Task" and root.get("version") == "1.2"
    assert text("Triggers/LogonTrigger/UserId") == SID  # without it only an administrator may make the task
    assert text("Triggers/LogonTrigger/Delay") is None
    assert (text("Principals/Principal/UserId"), text("Principals/Principal/LogonType"), text("Principals/Principal/RunLevel")) == (SID, "InteractiveToken", "LeastPrivilege")
    assert text("Actions/Exec/Command") == r"C:\Users\Çağrı & Oğul\Programs\Corium\Corium.exe" and text("Actions/Exec/Arguments") == "--wait"
    settings = {name: text(f"Settings/{name}") for name in ("ExecutionTimeLimit", "Priority", "MultipleInstancesPolicy", "DisallowStartIfOnBatteries",
                                                          "StopIfGoingOnBatteries", "RunOnlyIfIdle", "Enabled", "IdleSettings")}
    assert settings == {"ExecutionTimeLimit": "PT0S", "Priority": "4", "MultipleInstancesPolicy": "IgnoreNew", "DisallowStartIfOnBatteries": "false",
                        "StopIfGoingOnBatteries": "false", "RunOnlyIfIdle": "false", "Enabled": "true", "IdleSettings": None}


def test_commands_come_apart():
    assert autostart._split(r'"C:\a b\python.exe" -m corium --wait') == (r"C:\a b\python.exe", "-m corium --wait")
    assert autostart._split(r"C:\a\Corium.exe --wait") == (r"C:\a\Corium.exe", "--wait")
    assert autostart._split(r'"C:\a b\Corium.exe"') == (r"C:\a b\Corium.exe", "")


def test_on_and_off(computer):
    assert not autostart.enabled("Corium")
    autostart.enable("Corium", COMMAND)
    assert autostart.enabled("Corium") and list(computer.tasks) == [TASK] and not computer.run  # one start, not two
    assert not autostart.enabled("Kalendium")
    autostart.enable("Corium", None)
    assert not autostart.enabled("Corium") and not computer.tasks
    autostart.enable("Corium", None)  # nothing there: nothing happens


def test_the_run_key_where_no_task_can_be_made(computer):
    computer.refuses = PermissionError(None, "access denied", None, -2147024891)
    autostart.enable("Corium", COMMAND)
    assert computer.run == {"Corium": COMMAND} and not computer.tasks and autostart.enabled("Corium")
    computer.refuses = None
    autostart.enable("Corium", COMMAND)
    assert not computer.run and list(computer.tasks) == [TASK]


def test_off_removes_both(computer):
    computer.run["Corium"], computer.tasks[TASK] = COMMAND, "<Task/>"
    autostart.enable("Corium", None)
    assert not computer.run and not computer.tasks


def test_switched_off_elsewhere_is_off(computer):
    computer.run["Corium"], computer.approved["Corium"] = COMMAND, OFF
    assert autostart.switched_off("Corium") and not autostart.enabled("Corium")
    computer.approved["Corium"] = ON
    assert not autostart.switched_off("Corium") and autostart.enabled("Corium")
    del computer.run["Corium"]
    computer.tasks[TASK] = "<Task/>"
    computer.disabled.add(TASK)  # in the Task Scheduler
    assert not autostart.enabled("Corium")


def test_the_settings_win_over_an_old_switch(computer):
    computer.approved["Corium"], computer.refuses = OFF, PermissionError(None, "access denied", None, -2147024891)
    autostart.enable("Corium", COMMAND)  # to the Run key, where the old switch would hold it back
    assert autostart.enabled("Corium") and "Corium" not in computer.approved


def test_an_old_entry_becomes_a_task_once(computer):
    computer.run["Corium"], computer.approved["Corium"] = COMMAND.replace("Corium.exe", "corium.EXE"), ON
    assert move()
    assert list(computer.tasks) == [TASK] and "--wait" in computer.tasks[TASK] and not computer.run and autostart.enabled("Corium")
    asked = computer.asked
    assert not move() and computer.asked == asked  # nothing left to move, and not even a question


@pytest.mark.parametrize("why", ["never on", "switched off", "another copy", "a trial"])
def test_what_is_not_moved(computer, monkeypatch, why):
    if why != "never on":
        computer.run["Corium"] = r'"D:\stick\Corium.exe" --wait' if why == "another copy" else COMMAND
    if why == "switched off":
        computer.approved["Corium"] = OFF
    if why == "a trial":
        monkeypatch.setenv("IUM_HOME", "somewhere")
    before = dict(computer.run)
    assert not move() and computer.run == before and not computer.tasks and not computer.asked


def test_a_move_that_fails_keeps_the_entry(computer):
    computer.run["Corium"], computer.refuses = COMMAND, PermissionError(None, "access denied", None, -2147024891)
    assert move() and computer.run == {"Corium": COMMAND} and autostart.enabled("Corium")


def test_switched_off_while_it_waits_to_be_moved(computer):
    computer.run["Corium"] = COMMAND
    with autostart._turn:  # the settings page is at it
        thread = autostart.move("Corium", COMMAND)
        computer.run.clear()
    thread.join(5)
    assert not computer.tasks and not autostart.enabled("Corium")


def test_a_trial_never_reaches_the_task(computer, monkeypatch):
    computer.tasks[TASK] = "<Task/>"
    monkeypatch.setenv("IUM_HOME", "somewhere")
    autostart.enable("Corium", COMMAND)
    assert computer.run == {"Corium": COMMAND} and autostart.enabled("Corium")
    autostart.enable("Corium", None)
    assert not computer.run and list(computer.tasks) == [TASK] and not computer.asked
