"""Packs, releases and updates, with a server on this computer in GitHub's place."""

import functools
import json
import os
import subprocess
import sys
import textwrap
import threading
import time
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication

from iumkit import __version__, launch, packs, registry, release, updates
from iumkit.family import Family
from iumkit.manifest import Manifest, ManifestError
from iumkit.paths import family_root
from iumkit.store import read_json, write_json


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("IUM_HOME", str(tmp_path / "ium"))
    QCoreApplication.instance() or QCoreApplication([])
    path, modules = list(sys.path), set(sys.modules)
    yield tmp_path
    sys.path[:] = path
    for name in set(sys.modules) - modules:
        if name.split(".")[0] == "demo":
            del sys.modules[name]


def wait(check, seconds=8):
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        QCoreApplication.processEvents()
        time.sleep(0.005)
    return check()


def project(folder: Path, version="1.1.0", engine=__version__, needs=(), text="") -> Path:
    package = folder / "src" / "demo"
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text(f"VERSION = {version!r}\n{text}")
    write_json(package / "module.json", {"id": "demo", "name": "Demo", "version": version, "engine": engine, "commands": ["show"],
                                         "needs": list(needs), "update": "Someone/Demo"})
    return folder


def pack(tmp_path, version, **more):
    archive, _ = release.make_pack(project(tmp_path / f"code-{version}", version, **more) / "src" / "demo", tmp_path / "out")
    return packs.install(archive, "demo", version)


def bundled(tmp_path, version="1.0.0") -> Path:
    return project(tmp_path / "program", version) / "src"


# --- the family's settings ---
def test_family_settings_are_shared_and_checked():
    one, other = Family(), Family()
    seen = []
    other.changed.connect(seen.append)
    one.set("updates", "ask")
    one.set("theme_hue", 28)
    assert wait(lambda: other.get("updates") == "ask" and other.get("theme_hue") == 28)
    assert set(seen) == {"updates", "theme_hue"}
    other.set("theme_mode", "light")  # keeps what the first one wrote
    assert read_json(family_root() / "family.json", {}) == {"updates": "ask", "theme_hue": 28, "theme_mode": "light"}
    for key, value in (("updates", "always"), ("theme_mode", "blue"), ("theme_hue", 400), ("theme_hue", True)):
        with pytest.raises(TypeError):
            one.set(key, value)
    write_json(family_root() / "family.json", {"updates": "nonsense", "theme_mode": "auto"})
    one.reload()
    assert one.get("updates") == "auto" and one.get("theme_mode") == "auto"


# --- packs ---
def test_a_release_is_the_same_every_time_and_holds_no_programs(tmp_path):
    folder = project(tmp_path / "code")
    (folder / "src" / "demo" / "__pycache__").mkdir()
    (folder / "src" / "demo" / "__pycache__" / "x.pyc").write_bytes(b"x")
    setup = tmp_path / "Demo-1.1.0-setup.exe"
    setup.write_bytes(b"setup")
    first = release.make(folder, tmp_path / "a", setup, {"en": "News"})
    release.make(folder, tmp_path / "b", setup)
    assert (tmp_path / "a" / "Demo-1.1.0-pack.zip").read_bytes() == (tmp_path / "b" / "Demo-1.1.0-pack.zip").read_bytes()
    assert sorted(zipfile.ZipFile(tmp_path / "a" / "Demo-1.1.0-pack.zip").namelist()) == ["demo/__init__.py", "demo/module.json"]
    feed = updates.read_feed(first.read_bytes(), "demo")
    assert feed["version"] == "1.1.0" and feed["setup"]["size"] == 5 and feed["notes"] == {"en": "News"}
    (folder / "src" / "demo" / "fast.pyd").write_bytes(b"x")
    with pytest.raises(ValueError, match="fast"):
        release.make(folder, tmp_path / "c")


def test_the_newest_pack_that_fits_is_used(tmp_path):
    own = bundled(tmp_path)
    assert packs.best("demo", own).root == own
    pack(tmp_path, "1.2.0")
    pack(tmp_path, "1.10.0")
    pack(tmp_path, "9.0.0", engine="9.0.0")  # for a later engine
    pack(tmp_path, "8.0.0", needs=["nothing_like_this"])
    assert [p.version for p in packs.candidates("demo", own)] == ["1.10.0", "1.2.0", "1.0.0"]
    assert packs.missing(["json", "nothing_like_this", "no.such.thing"]) == ["nothing_like_this", "no.such.thing"]


@pytest.mark.parametrize("name", ["../evil.py", "demo/../../evil.py", "/evil.py", "C:/evil.py", "other/evil.py", "demo\\..\\..\\evil.py"])
def test_a_pack_cannot_write_elsewhere(tmp_path, name):
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as made:
        made.writestr("demo/module.json", "{}")
        info = zipfile.ZipInfo("x")
        info.filename = name
        made.writestr(info, "x")
    with pytest.raises(packs.PackError):
        packs.install(archive, "demo", "1.0.0")
    assert not list(tmp_path.rglob("evil.py")) and packs.candidates("demo") == []


def test_a_pack_says_what_it_is(tmp_path):
    archive, _ = release.make_pack(project(tmp_path / "code", "1.1.0") / "src" / "demo", tmp_path / "out")
    for wrong in (("demo", "1.2.0"), ("other", "1.1.0")):
        with pytest.raises(packs.PackError):
            packs.install(archive, *wrong)
    (tmp_path / "broken.zip").write_bytes(b"not a zip")
    with pytest.raises(packs.PackError):
        packs.install(tmp_path / "broken.zip", "demo", "1.1.0")
    with pytest.raises(packs.PackError):
        packs.folder("../demo")


def test_a_version_that_does_not_run_is_given_up(tmp_path):
    own = bundled(tmp_path)
    pack(tmp_path, "1.1.0")
    good = pack(tmp_path, "1.2.0")
    packs.choose("demo", own)
    packs.settled(good)
    pack(tmp_path, "1.3.0")
    assert [packs.choose("demo", own).version for _ in range(4)] == ["1.3.0", "1.3.0", "1.2.0", "1.2.0"]  # it never settled
    assert packs.is_bad("demo", "1.3.0")
    pack(tmp_path, "1.3.0")  # fetched again: a new chance
    assert packs.choose("demo", own).version == "1.3.0"
    packs.settled(packs.best("demo", own))
    assert sorted(p.name for p in packs.folder("demo").iterdir() if p.is_dir()) == ["1.2.0", "1.3.0"]  # the one before stays


def test_using_another_pack_forgets_the_first(tmp_path):
    import importlib

    packs.use(pack(tmp_path, "1.1.0"))
    assert importlib.import_module("demo").VERSION == "1.1.0"
    packs.use(pack(tmp_path, "1.2.0"))
    assert importlib.import_module("demo").VERSION == "1.2.0"


def test_a_packaged_program_starts_its_newest_pack_and_falls_back(tmp_path):
    """launch.main in a process of its own: `frozen` is made up, the rest is as in an installed program."""
    own = bundled(tmp_path)
    main = "\nimport json, sys\nfrom pathlib import Path\ndef main():\n    print(json.dumps([Path(__file__).parent.parent.name, sys.argv[1:]]), flush=True)\n    return 0\n"
    (own / "demo" / "main.py").write_text(main)
    code = project(tmp_path / "new", "1.1.0")
    (code / "src" / "demo" / "main.py").write_text("raise RuntimeError('does not start')")
    archive, _ = release.make_pack(code / "src" / "demo", tmp_path / "out")
    packs.install(archive, "demo", "1.1.0")
    (own / "demo" / "helper.py").write_text("import sys; print('helps', sys.argv[1:])")
    script = tmp_path / "program.py"
    script.write_text(textwrap.dedent(f"""
        import sys
        from pathlib import Path
        from iumkit import launch
        launch.bundled = lambda: Path({str(own)!r})
        started = []
        launch.subprocess.Popen = lambda command, **more: started.append(command)
        try:
            launch.main("demo")
        finally:
            print("AGAIN" if started else "DONE")
    """))
    run = lambda *arguments: subprocess.run([sys.executable, str(script), *arguments], capture_output=True, text=True, env=os.environ, check=False)
    first = run("--wait")
    assert first.returncode == 1 and "AGAIN" in first.stdout and packs.is_bad("demo", "1.1.0")
    second = run("--wait")
    assert second.returncode == 0 and json.loads(second.stdout.splitlines()[0]) == ["src", ["--wait"]]
    helped = run(launch.HELPER, str(own / "demo" / "helper.py"), "a")
    assert helped.stdout.splitlines()[0] == "helps ['a']"
    elsewhere = tmp_path / "elsewhere.py"
    elsewhere.write_text("print('no')")
    assert run(launch.HELPER, str(elsewhere)).returncode == 1


# --- the manifest and the registry ---
def test_needs_and_update_are_checked(tmp_path):
    file = project(tmp_path / "code", needs=["json", "winrt.windows.media"]) / "src" / "demo" / "module.json"
    manifest = Manifest.load(file)
    assert manifest.needs == ("json", "winrt.windows.media") and manifest.update == "Someone/Demo"
    good = read_json(file, {})
    for change in ({"needs": "json"}, {"needs": ["a b"]}, {"update": "https://x.y/z"}, {"update": "a/b/c"}, {"update": "../x"}):
        write_json(file, {**good, **change})
        with pytest.raises(ManifestError):
            Manifest.load(file)
    registry.register(manifest, sys.executable, "C:/packs")
    assert [(e["pack"], e["update"]) for e in registry.installed()] == [("C:/packs", "Someone/Demo")]


# --- updates ---
class Server:
    def __init__(self, folder: Path) -> None:
        self.folder, self.asked = folder, []
        outer = self

        class Quiet(SimpleHTTPRequestHandler):
            def log_message(self, *_args):
                outer.asked.append(self.path)

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(folder)))
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_port}"

    def publish(self, code: Path, version: str, setup: Path | None = None) -> None:
        files = self.folder / "Someone" / "Demo" / "releases" / "download" / f"v{version}"
        latest = self.folder / "Someone" / "Demo" / "releases" / "latest" / "download"
        latest.mkdir(parents=True, exist_ok=True)
        feed = release.make(code, files, setup, {"en": f"What is new in {version}"})
        if setup:
            (files / setup.name).write_bytes(setup.read_bytes())
        (latest / "update.json").write_bytes(feed.read_bytes())


@pytest.fixture
def server(tmp_path, monkeypatch):
    made = Server(tmp_path / "web")
    monkeypatch.setenv("IUM_UPDATES", made.url)
    yield made
    made.http.shutdown()


class Program:
    """A module that runs from a pack. `open`: its window is in use."""

    def __init__(self, version="1.0.0", packed=True) -> None:
        self.version, self.packed, self.open, self.renewed = version, packed, False, []
        self.updates = updates.Updates(Family(), lambda: [updates.Subject("demo", "Demo", self.version, "Someone/Demo", self.packed)], self.renew)
        self.told = []
        self.updates.found.connect(self.told.append)

    def renew(self, module_id, now):
        if self.open and not now:
            return False
        self.version = packs.best(module_id).version
        self.renewed.append(self.version)
        return True

    @property
    def state(self):
        return self.updates.entries[0]["state"]


def test_an_update_is_found_fetched_and_used_by_itself(tmp_path, server):
    server.publish(project(tmp_path / "code", "1.1.0"), "1.1.0")
    program = Program()
    assert program.state == updates.UNCHECKED
    program.updates.tick()
    assert wait(lambda: program.renewed == ["1.1.0"])
    assert program.state == updates.CURRENT and program.updates.count == 0 and program.told == []
    assert not list((family_root() / "updates").glob("*"))  # the download is gone once it is unpacked
    asked = len(server.asked)
    program.updates.tick()  # within the same day nobody asks again, in another program neither
    Program("1.1.0").updates.tick()
    wait(lambda: False, 0.3)
    assert len(server.asked) == asked


def test_it_waits_while_the_window_is_open(tmp_path, server):
    server.publish(project(tmp_path / "code", "1.1.0"), "1.1.0")
    program = Program()
    program.open = True
    program.updates.tick()
    assert wait(lambda: program.state == updates.READY)
    assert program.renewed == []
    program.open = False
    program.updates._use_ready()  # its timer, every 15 seconds
    assert program.renewed == ["1.1.0"]


def test_ask_tells_and_off_does_nothing(tmp_path, server):
    server.publish(project(tmp_path / "code", "1.1.0"), "1.1.0")
    program = Program()
    program.updates.setMode("off")
    program.updates.tick()
    wait(lambda: False, 0.3)
    assert server.asked == []
    program.updates.setMode("ask")
    program.updates.tick()
    assert wait(lambda: program.told == [["Demo"]])
    entry = program.updates.entries[0]
    assert (entry["state"], entry["latest"], entry["notes"]) == (updates.AVAILABLE, "1.1.0", {"en": "What is new in 1.1.0"})
    program.updates.check()
    assert wait(lambda: not program.updates.working)
    assert program.told == [["Demo"]]  # once for each version
    program.open = True
    program.updates.install("demo")
    assert wait(lambda: program.state == updates.READY)
    program.updates.install("demo")  # "now": even with the window open
    assert program.renewed == ["1.1.0"]


def test_a_newer_engine_needs_the_full_installer(tmp_path, server, monkeypatch):
    setup = tmp_path / "Demo-2.0.0-setup.exe"
    setup.write_bytes(b"a program")
    server.publish(project(tmp_path / "code", "2.0.0", engine="9.0.0"), "2.0.0", setup)
    ran, pages = [], []
    monkeypatch.setattr(updates.subprocess, "Popen", lambda command, **_more: ran.append(command))
    monkeypatch.setattr(updates.QDesktopServices, "openUrl", lambda url: pages.append(url.toString()))
    program = Program()
    program.updates.tick()
    assert wait(lambda: program.state == updates.SETUP)
    wait(lambda: False, 0.2)
    assert ran == [] and program.told == [["Demo"]]  # never by itself
    program.updates.install("demo")
    assert wait(lambda: ran)
    assert Path(ran[0][0]).read_bytes() == b"a program" and "/SILENT" in ran[0]
    monkeypatch.setattr(updates, "portable_root", lambda: tmp_path)  # nothing to install over: the page is shown
    program.updates.install("demo")
    assert pages == ["https://github.com/Someone/Demo/releases"]


def test_a_damaged_download_is_not_used(tmp_path, server):
    server.publish(project(tmp_path / "code", "1.1.0"), "1.1.0")
    file = next((tmp_path / "web").rglob("*-pack.zip"))
    file.write_bytes(file.read_bytes()[:-1] + b"x")
    program = Program()
    program.updates.tick()
    assert wait(lambda: program.state == updates.FAILED)
    assert "damaged" in program.updates.entries[0]["error"] and program.renewed == [] and packs.candidates("demo") == []
    assert not list((family_root() / "updates").glob("*"))
    server.publish(project(tmp_path / "code", "1.1.0"), "1.1.0")
    program.updates.install("demo")  # try again
    assert wait(lambda: program.renewed == ["1.1.0"])


def test_nothing_published_no_network_and_programs_from_source(tmp_path, server, monkeypatch):
    program = Program()
    program.updates.check()
    assert wait(lambda: program.state == updates.UNPUBLISHED)
    monkeypatch.setenv("IUM_UPDATES", "http://127.0.0.1:9")  # nobody listens there
    program.updates.check()
    assert wait(lambda: program.state == updates.FAILED)
    source = Program(packed=False)
    before = len(server.asked)
    source.updates.tick()
    assert source.state == updates.SOURCE and not source.updates.working and len(server.asked) == before


def test_a_version_that_failed_here_is_not_fetched_in_circles(tmp_path, server):
    server.publish(project(tmp_path / "code", "1.1.0"), "1.1.0")
    program = Program()
    program.renew = program.updates._renew = lambda _id, _now: True  # it started again, the new version did not run
    program.updates.tick()
    assert wait(lambda: program.state == updates.READY)
    packs.failed(packs.best("demo"))
    assert program.state == updates.FAILED
    asked = len(server.asked)
    program.updates.tick()
    wait(lambda: False, 0.3)
    assert len(server.asked) == asked and program.state == updates.FAILED


@pytest.mark.parametrize("change", [{"id": "other"}, {"schema": 2}, {"version": "new"}, {"pack": {"name": "../x.zip", "size": 1, "sha256": "0" * 64}},
                                    {"pack": {"name": "x.zip", "size": 0, "sha256": "0" * 64}}, {"pack": {"name": "x.zip", "size": 5, "sha256": "no"}}])
def test_a_wrong_feed_is_refused(change):
    good = {"schema": 1, "id": "demo", "version": "1.0.0", "engine": "0.3.0", "pack": None, "setup": None}
    updates.read_feed(json.dumps(good).encode(), "demo")
    with pytest.raises(updates.UpdateError):
        updates.read_feed(json.dumps({**good, **change}).encode(), "demo")


def test_only_this_computer_can_stand_in_for_github(monkeypatch):
    for other in ("https://example.com", "http://example.com", "http://127.0.0.1.example.com", "ftp://localhost"):
        monkeypatch.setenv("IUM_UPDATES", other)
        assert updates.base_url() == "https://github.com"


def test_many_new_versions_are_counted_instead_of_named():
    from iumkit.module import Module

    words = type("Bare", (), {"i18n": type("Texts", (), {"text": staticmethod(lambda key, **values: (key, values))})()})()
    assert Module.update_words(words, ["Corium", "Sonium"]) == ("update_found", {"names": "Corium, Sonium"})
    assert Module.update_words(words, ["Corium", "Sonium", "Trayium"]) == ("update_found_many", {"count": 3})
