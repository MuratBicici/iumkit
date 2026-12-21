"""Which ium modules are installed on this computer. Local files only, nothing is sent anywhere."""

import time
from pathlib import Path

from .manifest import Manifest
from .paths import family_root
from .store import read_json, write_json


def folder() -> Path:
    return family_root() / "modules"


def register(manifest: Manifest, executable: str, pack: str = "", always: bool = False, host: str = "") -> None:
    """`pack`: where the module's own code lies beside its program, for a host that is a packaged program itself.
    always: write it even when nothing is new, so a running host notices that the module was installed again.
    host: the id of the host the module belongs to, when it has no program of its own; then `executable` is the host's."""
    path = folder() / f"{manifest.id}.json"
    old = read_json(path, {})
    # entry: where a host finds the module's class, when the module is installed in the host's own Python
    entry = {"id": manifest.id, "name": manifest.name, "version": manifest.version, "executable": executable, "entry": manifest.entry,
             "pack": pack, "update": manifest.update, "host": host}
    mark = _mark(manifest.id)
    if host:
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text(host, encoding="utf-8")
    else:
        mark.unlink(missing_ok=True)
    if always or {k: old.get(k) for k in entry} != entry:
        write_json(path, {**entry, "since": old.get("since", int(time.time()))})


def _mark(module_id: str) -> Path:
    """Beside the packs of a module that belongs to a host. The uninstaller of the module's own program looks for it, and then leaves
    the packs and the entry alone (see the .iss files)."""
    return family_root() / "packs" / module_id / "host.txt"


def unregister(module_id: str) -> None:
    (folder() / f"{module_id}.json").unlink(missing_ok=True)


def installed() -> list[dict]:
    """Registered modules whose program still exists."""
    found = []
    for path in sorted(folder().glob("*.json")) if folder().is_dir() else []:
        entry = read_json(path, {})
        if entry.get("id") and entry.get("executable") and Path(entry["executable"]).exists():
            found.append(entry)
    return found


def siblings(module_id: str) -> list[dict]:
    return [entry for entry in installed() if entry["id"] != module_id]
