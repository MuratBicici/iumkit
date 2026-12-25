"""Starting: a command for a copy that is still being put together is not lost, and what every start would have to pay for is not there."""

import os
import subprocess
import sys
import textwrap
import threading
import time

import pytest
from PySide6.QtCore import QCoreApplication

from iumkit import __version__, app, launch, packs
from iumkit.app import Instance
from iumkit.paths import module_root
from iumkit.store import write_json


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("IUM_HOME", str(tmp_path / "ium"))
    QCoreApplication.instance() or QCoreApplication([])
    return module_root("busy")


def other(body: str) -> subprocess.Popen:
    """Another process, with `i` for the module's Instance there."""
    script = "import sys, time\nfrom iumkit.app import Instance\nfrom iumkit.paths import module_root\ni = Instance('busy', module_root('busy'))\n" + textwrap.dedent(body)
    return subprocess.Popen([sys.executable, "-c", script], env=os.environ, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)


def events(check, seconds=8):
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        QCoreApplication.processEvents()
        time.sleep(0.002)
    return check()


@pytest.mark.parametrize("command", ["i.send('show')", "i.tell('show')", "not i.claim('show')"])
def test_a_command_waits_until_the_other_copy_reads(home, command):
    own, heard = Instance("busy", home), []
    assert own.claim("wait")
    own.received.connect(heard.append)
    process = other(f"sys.exit(0 if {command} else 1)")
    threading.Event().wait(1.5)  # still importing, still making windows
    assert process.poll() is None  # it was let go after 0.4 s once, and the command with it
    assert events(lambda: process.poll() is not None and heard)
    assert process.returncode == 0 and heard == ["show"]
    own.release()


def test_a_command_nobody_read_was_not_sent(home):
    own = Instance("busy", home)
    assert own.claim("wait")
    process = other("from iumkit.app import send\nsys.exit(0 if send(i.name, 'show', 300) else 1)")
    assert process.wait(10) == 1
    own.release()


def test_quit_for_a_copy_that_does_not_listen_yet(home):
    own, heard = Instance("busy", home), []
    assert own._lock.tryLock(0)  # it has only just been started
    own.received.connect(heard.append)
    process = other("sys.exit(0 if i.tell('quit') else 1)")
    threading.Event().wait(0.8)
    assert process.poll() is None
    own._listen()
    assert events(lambda: process.poll() is not None and heard)
    assert process.returncode == 0 and heard == ["quit"]
    own.release()
    assert other("sys.exit(0 if i.tell('quit') else 1)").wait(10) == 1  # and nobody at all is no reason to wait


def test_a_host_takes_a_free_place_only(home):
    process = other("print(i.claim('wait'), flush=True); sys.stdin.readline(); __import__('os')._exit(3)")
    assert process.stdout.readline().strip() == "True"
    began, own = time.monotonic(), Instance("busy", home)
    assert own.claim_quietly() is False and time.monotonic() - began < 0.3  # it does not wait for an answer
    process.communicate("\n", timeout=10)  # it ends without a goodbye
    assert own.claim_quietly()
    own.release()


def test_two_starts_at_once_leave_one(home):
    """The first one is told by the second; both see the same thing whoever wins."""
    body = """
        from PySide6.QtCore import QCoreApplication
        a = QCoreApplication([])
        won, heard = i.claim('show'), []
        i.received.connect(heard.append)
        end = time.monotonic() + 3
        while won and not heard and time.monotonic() < end:
            a.processEvents(); time.sleep(0.002)
        print(won, heard, flush=True)
    """
    said = sorted(p.communicate(timeout=20)[0].strip() for p in [other(body), other(body)])
    assert said == ["False []", "True ['show']"]


def test_restarting(monkeypatch):
    assert app.restarting() is False
    monkeypatch.setattr(app, "_again", "wait")
    assert app.restarting() is True


def test_a_glance_at_the_newest_pack(home, tmp_path):
    def pack(root, version, **extra):
        write_json(root / "glad" / "module.json", {"id": "glad", "name": "Glad", "version": version, "engine": __version__, **extra})
    assert packs.glance("glad") is None
    pack(tmp_path / "own", "1.0.0")
    assert packs.glance("glad", tmp_path / "own").version == "1.0.0"
    for version in ("1.2.0", "1.10.0"):
        pack(packs.folder("glad") / version, version, early=True)
    seen = packs.glance("glad", tmp_path / "own")
    assert (seen.version, seen.early) == ("1.10.0", True)


def test_the_engine_does_not_bring_the_network_along():
    """Only a look for updates needs it, and that comes minutes after the start."""
    script = "import sys, iumkit.module, iumkit.updates, iumkit.autostart; print([m for m in ('urllib.request', 'http.client', 'ssl', 'email') if m in sys.modules])"
    assert subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60, check=True).stdout.strip() == "[]"


def test_the_packs_are_compiled_once(monkeypatch):
    monkeypatch.setattr(sys, "dont_write_bytecode", True)  # as PyInstaller sets it
    monkeypatch.setattr(sys, "argv", ["x"])

    class Stop(Exception):
        pass

    def stop(*_a, **_k):
        raise Stop
    monkeypatch.setattr(packs, "choose", stop)
    with pytest.raises(Stop):
        launch.main("busy")
    assert sys.dont_write_bytecode is False
