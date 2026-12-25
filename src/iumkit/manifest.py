"""module.json: what a module is called, which engine it needs, how it is started and what it puts on a bar."""

import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath

from .store import read_json

CAPSULES = ("left", "center", "right")
ENTRY = re.compile(r"[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)*:[A-Za-z_]\w*")
MODULE = re.compile(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)*")
REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_-][A-Za-z0-9._-]{0,99}")


class ManifestError(ValueError):
    pass


@dataclass(frozen=True)
class BarPiece:
    """One piece a module puts on a bar: a QML file of the module, the capsule it sits in and its place there (low first)."""

    id: str
    qml: str
    capsule: str = "right"
    order: int = 50

    @classmethod
    def read(cls, data, where: str) -> "BarPiece":
        if not isinstance(data, dict):
            raise ManifestError(f"{where}: a bar piece is not an object")
        piece_id, qml, capsule, order = data.get("id"), data.get("qml"), data.get("capsule", "right"), data.get("order", 50)
        if not isinstance(piece_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", piece_id):
            raise ManifestError(f"{where}: bad bar piece id {piece_id!r}")
        if not isinstance(qml, str) or not qml.endswith(".qml") or not _inside(qml):
            raise ManifestError(f"{where}: bar piece {piece_id}: bad qml {qml!r}")
        if capsule not in CAPSULES:
            raise ManifestError(f"{where}: bar piece {piece_id}: capsule must be one of {', '.join(CAPSULES)}")
        if not isinstance(order, int) or isinstance(order, bool) or not 0 <= order <= 999:
            raise ManifestError(f"{where}: bar piece {piece_id}: order must be 0-999")
        return cls(piece_id, qml, capsule, order)


def _inside(relative: str) -> bool:
    """A path inside the module's folder, written the same way on every system."""
    posix, windows = PurePosixPath(relative), PureWindowsPath(relative)
    return not (posix.is_absolute() or windows.is_absolute() or windows.drive or "\\" in relative or ".." in posix.parts)


def version_tuple(text: str) -> tuple[int, int, int]:
    match = re.fullmatch(r"(\d+)\.(\d+)(?:\.(\d+))?", text.strip())
    if not match:
        raise ManifestError(f"not a version: {text!r}")
    return tuple(int(part or 0) for part in match.groups())


def engine_fits(wanted: str, engine: str) -> bool:
    """`wanted` is the oldest engine a module works with. Before 1.0 the minor number may break things, after it the major."""
    want, have = version_tuple(wanted), version_tuple(engine)
    same_line = want[:2] == have[:2] if have[0] == 0 else want[0] == have[0]
    return same_line and have >= want


@dataclass(frozen=True)
class Manifest:
    id: str
    name: str
    version: str
    engine: str
    icon: str = ""
    summary: dict = field(default_factory=dict)
    commands: tuple[str, ...] = ("show",)
    entry: str = ""  # "package.module:Class", for a host such as Corium that runs the module inside itself
    bar: tuple[BarPiece, ...] = ()
    needs: tuple[str, ...] = ()  # imports besides Python, Qt and the engine; a host without them cannot run the module
    update: str = ""  # "owner/Repository" on GitHub, whose releases hold the updates
    early: bool = False  # a host starts it before the others: something is wrong on the screen until it runs (Gubernium)
    after_taskbar: bool = False  # a host starts it when Explorer's taskbar is there, because it stands in for it (Trayium)

    @classmethod
    def load(cls, path: Path) -> "Manifest":
        data = read_json(path, {})
        missing = [key for key in ("id", "name", "version", "engine") if not isinstance(data.get(key), str) or not data[key]]
        if missing:
            raise ManifestError(f"{path.name}: missing {', '.join(missing)}")
        if not re.fullmatch(r"[a-z][a-z0-9-]{1,39}", data["id"]):
            raise ManifestError(f"{path.name}: bad id {data['id']!r}")
        version_tuple(data["version"])
        version_tuple(data["engine"])
        commands = tuple(data.get("commands", ("show",)))
        if not commands or not all(re.fullmatch(r"[a-z][a-z0-9-]*", c) for c in commands):
            raise ManifestError(f"{path.name}: bad commands")
        entry = data.get("entry", "")
        if not isinstance(entry, str) or entry and not ENTRY.fullmatch(entry):
            raise ManifestError(f"{path.name}: bad entry {entry!r}")
        pieces = data.get("bar", [])
        if not isinstance(pieces, list):
            raise ManifestError(f"{path.name}: bar must be a list")
        bar = tuple(BarPiece.read(piece, path.name) for piece in pieces)
        if len({piece.id for piece in bar}) != len(bar):
            raise ManifestError(f"{path.name}: two bar pieces have the same id")
        needs, update = data.get("needs", []), data.get("update", "")
        if not isinstance(needs, list) or not all(isinstance(n, str) and MODULE.fullmatch(n) for n in needs):
            raise ManifestError(f"{path.name}: bad needs")
        if not isinstance(update, str) or update and not REPOSITORY.fullmatch(update):
            raise ManifestError(f"{path.name}: bad update {update!r}")
        early, after_taskbar = data.get("early", False), data.get("after_taskbar", False)
        if not isinstance(early, bool) or not isinstance(after_taskbar, bool):
            raise ManifestError(f"{path.name}: early and after_taskbar must be true or false")
        return cls(data["id"], data["name"], data["version"], data["engine"], data.get("icon", ""), data.get("summary", {}), commands, entry, bar, tuple(needs), update,
                   early, after_taskbar)
