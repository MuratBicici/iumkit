"""Module packs: a module's own code as a small zip, apart from the program that runs it.

An installed ium program is a runtime (Python, Qt and the engine) with a pack of its own beside it. Newer packs land in
`packs/<id>/<version>/<id>/` of the family's folder, and the newest one that fits is used: by the module's own program, and by
Corium for the modules it runs. A pack that does not start is marked bad and the one before it is used again.
"""

import logging
import os
import re
import shutil
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path, PurePosixPath

from . import __version__
from .manifest import Manifest, ManifestError, engine_fits, version_tuple
from .paths import family_root
from .store import read_json, write_json

log = logging.getLogger("ium.packs")
LIMIT = 64 * 1024 * 1024  # unpacked
NAME = re.compile(r"[a-z][a-z0-9_]{1,39}")


class PackError(ValueError):
    pass


@dataclass(frozen=True)
class Pack:
    """`root` goes on sys.path; the module's package is the folder inside it."""

    id: str
    version: str
    root: Path

    @property
    def number(self) -> tuple[int, int, int]:
        return version_tuple(self.version)


def folder(module_id: str) -> Path:
    if not NAME.fullmatch(module_id):
        raise PackError(f"bad id {module_id!r}")
    return family_root() / "packs" / module_id


def _state(module_id: str) -> dict:
    return read_json(folder(module_id) / "state.json", {})


def _write(module_id: str, **changes) -> None:
    write_json(folder(module_id) / "state.json", {**_state(module_id), **changes})


def missing(needs) -> list[str]:
    """The imports in `needs` this program does not have."""
    def there(name: str) -> bool:
        try:
            return find_spec(name) is not None
        except (ImportError, ValueError):
            return False
    return [name for name in needs if not there(name)]


def read(root: Path, module_id: str) -> Manifest | None:
    """The module.json of a pack, or None when the pack cannot be used by this program."""
    try:
        manifest = Manifest.load(root / module_id / "module.json")
    except ManifestError as error:
        log.warning("The pack in %s is not used: %s", root, error)
        return None
    return manifest if manifest.id == module_id else None


def usable(manifest: Manifest, engine: str = __version__) -> bool:
    return engine_fits(manifest.engine, engine) and not missing(manifest.needs)


def candidates(module_id: str, bundled: Path | None = None) -> list[Pack]:
    """Every pack that can run here, the newest first. `bundled`: the one that came with the program; it is never bad."""
    found, bad = {}, _state(module_id).get("bad", [])
    if bundled and Path(bundled).is_dir() and (manifest := read(Path(bundled), module_id)) and usable(manifest):
        found[manifest.version] = Pack(module_id, manifest.version, Path(bundled))
    here = folder(module_id)
    for root in here.iterdir() if here.is_dir() else []:
        if not root.is_dir() or not re.fullmatch(r"\d+(\.\d+){1,2}", root.name) or root.name in bad or root.name in found:
            continue
        manifest = read(root, module_id)
        if manifest and manifest.version == root.name and usable(manifest):
            found[root.name] = Pack(module_id, root.name, root)
    return sorted(found.values(), key=lambda pack: pack.number, reverse=True)


def best(module_id: str, bundled: Path | None = None) -> Pack | None:
    return next(iter(candidates(module_id, bundled)), None)


def glance(module_id: str, bundled: Path | None = None) -> Manifest | None:
    """What the newest pack says about itself. Quick, and only for planning: whether it can run here is not asked."""
    here, bad = folder(module_id), _state(module_id).get("bad", [])
    fetched = [p for p in here.iterdir() if p.is_dir() and re.fullmatch(r"\d+(\.\d+){1,2}", p.name) and p.name not in bad] if here.is_dir() else []
    roots = [*([Path(bundled)] if bundled else []), *([max(fetched, key=lambda p: version_tuple(p.name))] if fetched else [])]
    return max((m for m in (read(root, module_id) for root in roots) if m), key=lambda m: version_tuple(m.version), default=None)


def _checked(archive: zipfile.ZipFile, module_id: str) -> None:
    total = 0
    for info in archive.infolist():
        path = PurePosixPath(info.filename)
        if "\\" in info.filename or ":" in info.filename or path.is_absolute() or ".." in path.parts or path.parts[:1] != (module_id,):
            raise PackError(f"a file outside the module's folder: {info.filename!r}")
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise PackError(f"a link: {info.filename!r}")
        total += info.file_size
    if total > LIMIT:
        raise PackError("too big")


def install(archive: Path, module_id: str, version: str) -> Pack:
    """Unpacks a downloaded pack. It appears under its version only when all of it is there."""
    here = folder(module_id)
    here.mkdir(parents=True, exist_ok=True)
    target = here / version
    temp = Path(tempfile.mkdtemp(prefix=".new-", dir=here))
    try:
        with zipfile.ZipFile(archive) as opened:
            _checked(opened, module_id)
            opened.extractall(temp)
        manifest = read(temp, module_id)
        if manifest is None or manifest.version != version:
            raise PackError(f"not {module_id} {version}")
        if target.is_dir():  # the same version from an earlier try
            shutil.rmtree(target)
        os.replace(temp, target)
    except (OSError, zipfile.BadZipFile, NotImplementedError, RuntimeError) as error:
        raise PackError(str(error)) from error
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    state = _state(module_id)
    if version in state.get("bad", []):
        _write(module_id, bad=[v for v in state["bad"] if v != version])
    return Pack(module_id, version, target)


def keep(pack: Pack) -> Pack:
    """The same pack in the family's folder: for a host that goes on running a module whose own program is about to go."""
    target = folder(pack.id) / pack.version
    if pack.root == target:
        return pack
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".new-", dir=target.parent))
    try:
        shutil.copytree(pack.root / pack.id, temp / pack.id, ignore=shutil.ignore_patterns("__pycache__"))
        if target.is_dir():
            shutil.rmtree(target)
        os.replace(temp, target)
    except OSError as error:
        raise PackError(str(error)) from error
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    _write(pack.id, good=pack.version, trying={}, bad=[v for v in _state(pack.id).get("bad", []) if v != pack.version])
    return Pack(pack.id, pack.version, target)


def remove(module_id: str) -> None:
    """Every pack of a module, and what is known about them. The module's settings are elsewhere and stay."""
    shutil.rmtree(folder(module_id), ignore_errors=True)


# --- a new version proves itself: it is "trying" until it has run for a while ---
def _alive(pid: int) -> bool:
    if not pid or sys.platform != "win32":
        return False
    import ctypes

    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return False
    running = kernel.WaitForSingleObject(handle, 0) == 0x102
    kernel.CloseHandle(handle)
    return running


def choose(module_id: str, bundled: Path | None = None) -> Pack | None:
    """The pack to start now. One that twice did not run for long enough to be `settled` is given up, the next one is tried."""
    for pack in candidates(module_id, bundled):
        state = _state(module_id)
        if bundled and pack.root == Path(bundled) or state.get("good") == pack.version:
            return pack
        trying = state.get("trying") if isinstance(state.get("trying"), dict) else {}
        count = trying.get("count", 0) if trying.get("version") == pack.version else 0
        if count and trying.get("pid") != os.getpid() and _alive(trying.get("pid", 0)):
            return pack  # another copy of the program is just proving it
        if count >= 2:
            failed(pack)
            continue
        _write(module_id, trying={"version": pack.version, "count": count + 1, "pid": os.getpid()})
        return pack
    return None


def settled(pack: Pack) -> None:
    if _state(pack.id) and _state(pack.id).get("good") != pack.version:
        _write(pack.id, good=pack.version, trying={})
    clean(pack)


def failed(pack: Pack) -> None:
    log.error("%s %s did not start, it is not used again", pack.id, pack.version)
    state = _state(pack.id)
    _write(pack.id, bad=sorted({*state.get("bad", []), pack.version}), trying={})


def is_bad(module_id: str, version: str) -> bool:
    return version in _state(module_id).get("bad", [])


def clean(used: Pack) -> None:
    """Older packs go, except the one before the pack in use. Only folders this module made are touched."""
    here = folder(used.id)
    if not here.is_dir():
        return
    older = sorted((version_tuple(p.name), p) for p in here.iterdir() if p.is_dir() and re.fullmatch(r"\d+(\.\d+){1,2}", p.name) and version_tuple(p.name) < used.number)
    for _number, path in older[:-1]:
        shutil.rmtree(path, ignore_errors=True)


# --- using a pack ---
def use(pack: Pack) -> None:
    """Imports of the module come from this pack from now on; what was imported from another one is forgotten."""
    for name in [n for n in sys.modules if n == pack.id or n.startswith(pack.id + ".")]:
        del sys.modules[name]
    own = str(folder(pack.id))
    sys.path[:] = [p for p in sys.path if not (p == str(pack.root) or p.startswith(own + os.sep))]
    sys.path.insert(0, str(pack.root))
    import importlib

    importlib.invalidate_caches()
