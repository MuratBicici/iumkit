"""Updates of ium modules, from the releases of their repositories on GitHub.

Each release carries `update.json` (see `iumkit.release`), the module's pack and its full installer. Once a day the newest
`update.json` is read; that is a plain download of a public file, and nothing about the user or the computer goes with it.

A pack holds only the module's own code, so it is small and needs no installer. When a release needs a newer engine or a package
this program does not have, the whole program has to be replaced: then the full installer is offered, and it runs only when the user
says so.

Who does the work: Corium for itself and the modules it runs, a module on its own for itself (see `Module.update_subjects`).
"""

import json
import logging
import os
import re
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import Property, QObject, QRunnable, QThreadPool, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from . import __version__, packs
from .family import UPDATES, Family
from .manifest import REPOSITORY, ManifestError, engine_fits, version_tuple
from .paths import family_root, portable_root
from .store import read_json, write_json

log = logging.getLogger("ium.updates")
GITHUB = "https://github.com"
DAY = 24 * 3600
FEED_LIMIT, PACK_LIMIT, SETUP_LIMIT = 64 * 1024, 32 * 1024 * 1024, 400 * 1024 * 1024
SILENT = ("/SILENT", "/SP-", "/SUPPRESSMSGBOXES", "/NORESTART")  # an installer that shows how far it is and asks nothing
FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}")

SOURCE, UNCHECKED, UNPUBLISHED, CURRENT, AVAILABLE, LOADING, READY, SETUP, HOST, FAILED = (
    "source", "unchecked", "unpublished", "current", "available", "loading", "ready", "setup", "host", "failed")


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class Subject:
    """Something that can be updated. `packed`: its code comes from a pack; False: it runs from source and is not replaced.
    `whole`: it has a program of its own, which its full installer replaces; False: it belongs to a host, whose update it waits for."""

    id: str
    name: str
    version: str
    repository: str
    packed: bool = True
    whole: bool = True


def base_url() -> str:
    """GitHub. For trying updates out, IUM_UPDATES may name a server on this computer."""
    other = os.environ.get("IUM_UPDATES", "").rstrip("/")
    return other if other and urlsplit(other).scheme == "http" and urlsplit(other).hostname in ("127.0.0.1", "localhost") else GITHUB


def read_feed(data: bytes, module_id: str) -> dict:
    """update.json, checked: only what is used, and only names that stay inside the release."""
    try:
        feed = json.loads(data)
        version_tuple(feed["version"])
        version_tuple(feed["engine"])
    except (ValueError, KeyError, TypeError, AttributeError, ManifestError) as error:
        raise UpdateError(f"update.json cannot be read: {error}") from error
    if feed.get("id") != module_id:
        raise UpdateError(f"update.json is for {feed.get('id')!r}")
    if feed.get("schema") != 1:
        raise UpdateError("update.json is of a newer kind")
    out = {"version": feed["version"], "engine": feed["engine"]}
    needs = feed.get("needs", [])
    out["needs"] = [n for n in needs if isinstance(n, str)] if isinstance(needs, list) else []
    notes = feed.get("notes", {})
    out["notes"] = {k: str(v)[:2000] for k, v in notes.items() if isinstance(k, str)} if isinstance(notes, dict) else {}
    for part, limit in (("pack", PACK_LIMIT), ("setup", SETUP_LIMIT)):
        file = feed.get(part)
        if file is None:
            out[part] = None
            continue
        good = isinstance(file, dict) and FILE.fullmatch(str(file.get("name", ""))) and re.fullmatch(r"[0-9a-f]{64}", str(file.get("sha256", "")))
        if not good or not isinstance(file.get("size"), int) or not 0 < file["size"] <= limit:
            raise UpdateError(f"update.json: bad {part}")
        out[part] = {"name": file["name"], "size": file["size"], "sha256": file["sha256"]}
    return out


def by_pack(feed: dict, engine: str = __version__) -> bool:
    """Can this program run the release's pack, or does it need a newer program?"""
    return bool(feed["pack"]) and engine_fits(feed["engine"], engine) and not packs.missing(feed["needs"])


# Python's network parts (urllib.request with http, email and ssl, and hashlib) are imported by the functions that use them, which
# run on worker threads: at the top they would hold up every start, before anything is on the screen, for a look once a day.
def _open(url: str):
    import urllib.request

    request = urllib.request.Request(url, headers={"User-Agent": "ium-updater", "Accept": "*/*"})
    answer = urllib.request.urlopen(request, timeout=20)
    if urlsplit(url).scheme == "https" and urlsplit(answer.url).scheme != "https":
        answer.close()
        raise UpdateError("led away from https")
    return answer


def fetch(url: str, limit: int) -> bytes | None:
    """None when there is no such file."""
    import urllib.error

    try:
        with _open(url) as answer:
            data = answer.read(limit + 1)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise UpdateError(f"the server said {error.code}") from error
    except OSError as error:
        raise UpdateError(str(getattr(error, "reason", error))) from error
    if len(data) > limit:
        raise UpdateError("the answer is too long")
    return data


def download(url: str, file: dict, target: Path, progress: Callable[[float], None] = lambda part: None) -> Path:
    """Into `target`, which appears only when size and sha256 are right."""
    import hashlib

    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + f".{os.getpid()}.part")
    seen, digest, told = 0, hashlib.sha256(), 0.0
    try:
        with _open(url) as answer, temp.open("wb") as out:
            while block := answer.read(256 * 1024):
                seen += len(block)
                if seen > file["size"]:
                    raise UpdateError("longer than announced")
                digest.update(block)
                out.write(block)
                if time.monotonic() - told > 0.1:
                    told = time.monotonic()
                    progress(seen / file["size"])
        if seen != file["size"] or digest.hexdigest() != file["sha256"]:
            raise UpdateError("the download is damaged")
        os.replace(temp, target)
    except OSError as error:
        raise UpdateError(str(getattr(error, "reason", error))) from error
    finally:
        temp.unlink(missing_ok=True)
    return target


def find(repository: str, module_id: str) -> dict | None:
    """The newest release of a module; None when nothing has been published. For a worker thread."""
    data = fetch(f"{base_url()}/{repository}/releases/latest/download/update.json", FEED_LIMIT)
    return read_feed(data, module_id) if data is not None else None


def get(repository: str, version: str, file: dict, progress: Callable[[float], None] = lambda part: None) -> Path:
    """Downloads one file of a release into the family's `updates` folder. For a worker thread."""
    return download(f"{base_url()}/{repository}/releases/download/v{version}/{file['name']}", file, family_root() / "updates" / file["name"], progress)


class _Job(QRunnable):
    class Signals(QObject):
        done = Signal(object, object)  # (result, error)
        progress = Signal(float)

    def __init__(self, work: Callable) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.work, self.signals = work, _Job.Signals()

    def run(self) -> None:
        try:
            result, error = self.work(self.signals.progress.emit), None
        except (UpdateError, packs.PackError) as wrong:
            result, error = None, str(wrong)
        except Exception as wrong:
            log.exception("An update step failed")
            result, error = None, str(wrong)
        try:
            self.signals.done.emit(result, error)
        except RuntimeError:
            pass  # the program has ended meanwhile


class Jobs:
    """Work on threads. `done(result, error)` and `progress(part)` are called on the main thread; error is a text or None."""

    def __init__(self) -> None:
        self._running: set[_Job] = set()

    def start(self, work: Callable, done: Callable, progress: Callable | None = None) -> None:
        """`work(progress)` returns the result, or raises."""
        job = _Job(work)
        self._running.add(job)

        def finish(result, error):
            QTimer.singleShot(0, lambda: self._running.discard(job))  # its signal is still being delivered
            done(result, error)

        job.signals.done.connect(finish)
        if progress:
            job.signals.progress.connect(progress)
        QThreadPool.globalInstance().start(job)


class Updates(QObject):
    """In QML: `system.updates`: entries, working, count, checked, mode, check(), install(id), installAll(), page(id).

    subjects(): what is looked after, asked anew each time. renew(id, now): start using what is newest on disk; it returns
    False when a window is open and `now` is not set, and is asked again a little later.
    """

    changed = Signal()
    found = Signal(list)  # names with an update the user should decide about (mode "ask", or a full installer)

    def __init__(self, family: Family, subjects: Callable[[], list[Subject]], renew: Callable[[str, bool], bool], engine: str = __version__) -> None:
        super().__init__()
        self._family, self._subjects, self._renew, self._engine = family, subjects, renew, engine
        self._path = family_root() / "updates.json"
        self._known: dict = self._load()  # id -> {checked, feed, state}
        self._busy: dict[str, float] = {}   # id -> how much is downloaded
        self._checking: set[str] = set()
        self._errors: dict[str, str] = {}
        self._jobs = Jobs()
        self._told: set[tuple[str, str]] = set()
        self._install_after = False
        self._asked: set[str] = set()       # the user wants these used as soon as that is possible
        self._tick = QTimer(self, interval=3600_000)
        self._tick.timeout.connect(self.tick)
        self._waiting = QTimer(self, interval=15_000)  # an update that waits for a window to close
        self._waiting.timeout.connect(self._use_ready)
        family.changed.connect(lambda key: (self.changed.emit(), self.tick()) if key == "updates" and self._tick.isActive() else self.changed.emit())

    def start(self) -> None:
        self._tick.start()
        QTimer.singleShot(45_000, self, self.tick)

    def stop(self) -> None:
        self._tick.stop()
        self._waiting.stop()

    # --- what is known ---
    def _load(self) -> dict:
        out = {}
        for module_id, entry in read_json(self._path, {}).items():
            if not isinstance(entry, dict) or not isinstance(entry.get("checked"), int):
                continue
            try:
                feed = read_feed(json.dumps({**entry["feed"], "id": module_id, "schema": 1}).encode(), module_id) if entry.get("feed") else None
            except (UpdateError, TypeError):
                continue
            out[module_id] = {"checked": entry["checked"], "feed": feed}
        return out

    def _known_of(self, module_id: str) -> dict:
        entry = self._known.get(module_id)
        return entry if isinstance(entry, dict) else {}

    def _feed(self, subject: Subject) -> dict | None:
        """The release found, when it is newer than what runs and has not failed here."""
        feed = self._known_of(subject.id).get("feed")
        if feed is None or version_tuple(feed["version"]) <= version_tuple(subject.version):
            return None
        return feed

    def _by_pack(self, feed: dict) -> bool:
        return by_pack(feed, self._engine)

    def _on_disk(self, subject: Subject, feed: dict) -> bool:
        return any(pack.version == feed["version"] for pack in packs.candidates(subject.id))

    def state(self, subject: Subject) -> str:
        if subject.id in self._busy:
            return LOADING
        feed = self._feed(subject)
        if feed is None:
            if not subject.packed:
                return SOURCE
            known = self._known_of(subject.id)
            return FAILED if subject.id in self._errors else UNCHECKED if not known.get("checked") else UNPUBLISHED if known.get("feed") is None else CURRENT
        if not subject.packed:
            return SOURCE
        if not self._by_pack(feed):
            return SETUP if subject.whole else HOST
        if packs.is_bad(subject.id, feed["version"]) or subject.id in self._errors:
            return FAILED
        return READY if self._on_disk(subject, feed) else AVAILABLE

    def _entries(self) -> list[dict]:
        out = []
        for subject in self._subjects():
            feed = self._feed(subject) or {}
            file = (feed.get("pack") if feed and self._by_pack(feed) else feed.get("setup")) or {}
            out.append({"id": subject.id, "name": subject.name, "version": subject.version, "state": self.state(subject), "latest": feed.get("version", ""),
                        "notes": feed.get("notes", {}), "size": file.get("size", 0), "progress": self._busy.get(subject.id, 0.0),
                        "error": self._errors.get(subject.id, ""), "page": bool(subject.repository), "checking": subject.id in self._checking})
        return out

    entries = Property("QVariantList", _entries, notify=changed)
    count = Property(int, lambda self: sum(e["state"] in (AVAILABLE, SETUP, READY) for e in self._entries()), notify=changed)
    working = Property(bool, lambda self: bool(self._checking or self._busy), notify=changed)
    checked = Property(float, lambda self: 1000.0 * min((self._known_of(s.id).get("checked", 0) for s in self._subjects()), default=0), notify=changed)
    mode = Property(str, lambda self: self._family.get("updates"), notify=changed)

    @Slot(str)
    def setMode(self, mode: str) -> None:
        if mode in UPDATES:
            self._family.set("updates", mode)

    # --- looking ---
    def tick(self) -> None:
        """Once an hour: a look on the network when the last one is a day old. Programs run from source are left alone."""
        self._use_ready()
        if self._family.get("updates") == "off" or self._checking:
            return
        self._known = {**self._known, **self._load()}  # another ium program may have looked
        due = [s for s in self._subjects() if s.packed and not 0 <= time.time() - self._known_of(s.id).get("checked", 0) < DAY]
        auto = self._family.get("updates") == "auto"
        if due:
            self._look(due, install=auto)
        elif auto:
            self.installAll()

    @Slot()
    def check(self) -> None:
        self._look(self._subjects(), install=False)

    def _look(self, subjects: list[Subject], install: bool) -> None:
        subjects = [s for s in subjects if REPOSITORY.fullmatch(s.repository) and s.id not in self._checking and s.id not in self._busy]
        if not subjects:
            return
        self._install_after = install
        for subject in subjects:
            self._checking.add(subject.id)
            self._errors.pop(subject.id, None)
            self._jobs.start(lambda _progress, subject=subject: find(subject.repository, subject.id), lambda feed, error, subject=subject: self._looked(subject, feed, error))
        self.changed.emit()

    def _looked(self, subject: Subject, feed: dict | None, error: str | None) -> None:
        self._checking.discard(subject.id)
        if error is None:
            self._known[subject.id] = {"checked": int(time.time()), "feed": feed}
        else:
            log.warning("No look for %s: %s", subject.name, error)
            self._errors[subject.id] = error
        if not self._checking:
            self._save()
            if self._install_after:
                self.installAll()
            self._tell()
        self.changed.emit()

    def _save(self) -> None:
        try:
            write_json(self._path, {**self._load(), **self._known})
        except OSError as error:
            log.warning("What was found could not be saved: %s", error)

    def _tell(self) -> None:
        auto = self._family.get("updates") == "auto"
        new = [e for e in self._entries() if (e["state"] == SETUP or e["state"] == AVAILABLE and not auto) and (e["id"], e["latest"]) not in self._told]
        self._told |= {(e["id"], e["latest"]) for e in new}
        if new:
            self.found.emit([e["name"] for e in new])

    # --- installing ---
    @Slot()
    def installAll(self) -> None:
        """Every pack. Full installers wait for a click of their own."""
        for entry in self._entries():
            if entry["state"] == AVAILABLE:
                self.install(entry["id"])

    @Slot(str)
    def install(self, module_id: str) -> None:
        subject = next((s for s in self._subjects() if s.id == module_id), None)
        feed = self._feed(subject) if subject else None
        if feed is None or not subject.packed or module_id in self._busy or not REPOSITORY.fullmatch(subject.repository):
            return
        self._errors.pop(module_id, None)
        small = self._by_pack(feed)
        if not small and not subject.whole:
            return  # its host has to be updated first
        if small and self._on_disk(subject, feed):
            self._use(module_id, now=True)  # a click on one that waits: now, even with a window open
            return
        file = feed["pack"] if small else feed["setup"]
        if file is None or not small and portable_root():
            self.page(module_id)  # nothing to run here: the release's page
            return
        self._busy[module_id] = 0.0

        def work(progress):
            target = get(subject.repository, feed["version"], file, progress)
            if small:
                try:
                    packs.install(target, module_id, feed["version"])
                finally:
                    target.unlink(missing_ok=True)
            return target

        self._jobs.start(work, lambda result, error: self._loaded(subject, small, result, error), lambda part: self._progress(module_id, part))
        self.changed.emit()

    def _progress(self, module_id: str, part: float) -> None:
        if module_id in self._busy:
            self._busy[module_id] = part
            self.changed.emit()

    def _loaded(self, subject: Subject, small: bool, result: Path | None, error: str | None) -> None:
        self._busy.pop(subject.id, None)
        if error is not None:
            log.warning("%s was not updated: %s", subject.name, error)
            self._errors[subject.id] = error
        elif small:
            self._use(subject.id)
        else:
            self._run_setup(result)
        self.changed.emit()

    def _run_setup(self, setup: Path) -> None:
        """The installer asks this program to quit and starts the new one."""
        log.info("Starting %s", setup.name)
        subprocess.Popen([str(setup), *SILENT], close_fds=True)

    def _use(self, module_id: str, now: bool = False) -> None:
        if self._renew(module_id, now):
            self._asked.discard(module_id)
        else:
            self._asked.add(module_id)
            self._waiting.start()
        self.changed.emit()

    def _use_ready(self) -> None:
        """Packs that are on disk but not in use: a window was open, or another ium program fetched them."""
        self._waiting.stop()
        self._known = {**self._known, **self._load()}
        for subject in self._subjects():
            if (self._family.get("updates") != "off" or subject.id in self._asked) and self.state(subject) == READY:
                self._use(subject.id)
        self.changed.emit()

    @Slot(str)
    def page(self, module_id: str) -> None:
        subject = next((s for s in self._subjects() if s.id == module_id), None)
        if subject and REPOSITORY.fullmatch(subject.repository):
            QDesktopServices.openUrl(QUrl(f"{GITHUB}/{subject.repository}/releases"))


def tidy() -> None:
    """Full installers stay on disk while they run; older ones go."""
    here = family_root() / "updates"
    for path in here.glob("*") if here.is_dir() else []:
        try:
            if path.suffix in (".exe", ".part", ".zip") and time.time() - path.stat().st_mtime > DAY:
                path.unlink()
        except OSError:
            pass

