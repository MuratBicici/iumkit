"""Starts an installed ium program: the newest pack of its module that works. Used by the packaged programs only.

    from iumkit.launch import main
    main("kalendium")
"""

import runpy
import subprocess
import sys
from pathlib import Path

HELPER = "--ium-helper"
current = None  # the pack this program runs from; None when it runs from source


def bundled() -> Path:
    """The packs that came with the program: `pack/<id>/`."""
    return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "pack"


def helper_command(script: Path) -> list[str]:
    """Runs one of a module's Qt-free helper scripts in a process of its own, from source and from a packaged program."""
    if getattr(sys, "frozen", False):
        return [sys.executable, HELPER, str(script)]
    return [sys.executable, "-I", str(script)]


def _helper(script: str) -> None:
    from .paths import family_root

    path = Path(script).resolve()
    places = [bundled().resolve(), (family_root() / "packs").resolve()]
    others = [Path(p).resolve() for p in _registered()]
    if path.suffix != ".py" or not any(path.is_relative_to(place) for place in (*places, *others)):
        sys.exit(f"not a helper of an ium module: {script}")
    sys.argv = [str(path), *sys.argv[3:]]
    runpy.run_path(str(path), run_name="__main__")


def _registered() -> list[str]:
    from . import registry

    return [entry["pack"] for entry in registry.installed() if entry.get("pack")]


def main(module_id: str) -> None:
    global current
    # PyInstaller switches this off, and then every start compiles the packs' code again: with ten modules a third of the time until
    # Corium is complete. The compiled files lie in `__pycache__` beside the code and go with it; Python looks at the date and size of
    # the code before it uses one. Where nothing can be written, nothing is.
    sys.dont_write_bytecode = False
    if len(sys.argv) > 2 and sys.argv[1] == HELPER:
        _helper(sys.argv[2])
        return
    from . import packs

    own = bundled()
    pack = packs.choose(module_id, own)
    if pack is None:
        sys.exit(f"{module_id} is not there")
    packs.use(pack)
    current = pack
    try:
        code = _run(module_id)
    except Exception:
        if pack.root == own:
            raise
        packs.failed(pack)
        subprocess.Popen([sys.executable, *sys.argv[1:]])  # Qt may be half started: again in a new process
        sys.exit(1)
    packs.settled(pack)
    sys.exit(code)


def _run(module_id: str) -> int:
    import importlib

    return importlib.import_module(f"{module_id}.main").main()
