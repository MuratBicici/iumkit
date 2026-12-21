"""Makes a release of a module: its pack and update.json, to go beside its installer.

    python -m iumkit.release <module folder> [--out dist] [--setup dist/Name-1.2.0-setup.exe] [--notes notes.json]

notes.json: {"en": "...", "tr": "..."}. The release on GitHub has to be tagged v<version> and carry every file made here.
"""

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

from .manifest import Manifest

SKIP = {"__pycache__"}
NATIVE = {".pyd", ".dll", ".exe", ".so"}


def files(package: Path) -> list[Path]:
    """What belongs into the pack: everything in the package but caches."""
    found = [p for p in sorted(package.rglob("*")) if p.is_file() and not SKIP & set(p.parts) and p.suffix != ".pyc"]
    if native := [p.name for p in found if p.suffix.lower() in NATIVE]:
        raise ValueError(f"a pack holds no programs: {', '.join(native)}")
    return found


def make_pack(package: Path, out: Path) -> tuple[Path, Manifest]:
    """The same files give the same zip, byte for byte."""
    manifest = Manifest.load(package / "module.json")
    if package.name != manifest.id:
        raise ValueError(f"the folder {package.name} is not named after the module {manifest.id}")
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{manifest.name}-{manifest.version}-pack.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files(package):
            info = zipfile.ZipInfo(f"{manifest.id}/{path.relative_to(package).as_posix()}", (2020, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o100644 << 16
            archive.writestr(info, path.read_bytes())
    return target, manifest


def _file(path: Path) -> dict:
    return {"name": path.name, "size": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def make(folder: Path, out: Path, setup: Path | None = None, notes: dict | None = None) -> Path:
    packages = [p.parent for p in (folder / "src").glob("*/module.json")]
    if len(packages) != 1:
        raise ValueError(f"{folder}: one module.json is expected under src")
    pack, manifest = make_pack(packages[0], out)
    feed = {"schema": 1, "id": manifest.id, "version": manifest.version, "engine": manifest.engine, "needs": list(manifest.needs),
            "pack": _file(pack), "setup": _file(setup) if setup else None, "notes": notes or {}}
    target = out / "update.json"
    target.write_text(json.dumps(feed, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(prog="iumkit.release")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--setup", type=Path)
    parser.add_argument("--notes", type=Path)
    given = parser.parse_args()
    notes = json.loads(given.notes.read_text(encoding="utf-8")) if given.notes else None
    made = make(given.folder.resolve(), (given.out or given.folder / "dist").resolve(), given.setup, notes)
    print(made)
    return 0


if __name__ == "__main__":
    sys.exit(main())
