"""Builds the packaged program of a module with PyInstaller. A module's spec file is only this:

    from iumkit.packaging import build
    build("kalendium", SPECPATH)

The program is a runtime: Python with its whole standard library, Qt and the engine. The module's own code goes beside it as a pack
(`pack/<id>/`), so an update of the module does not need a new program (see iumkit.launch and iumkit.packs). Because later packs may
import more than the first one, nothing is left out for not being imported today.
"""

import sys
from importlib.util import find_spec
from pathlib import Path

from .manifest import Manifest
from .packs import missing
from .release import files

QT = ("QtCore", "QtGui", "QtWidgets", "QtNetwork", "QtQml", "QtQuick")
# Parts of Qt no ium window loads
UNUSED = ("QtQuick/VirtualKeyboard", "QtQuick3D", "QtTest", "QtQuick/LocalStorage", "QtQuick/Particles", "VirtualKeyboard", "Qt6Designer", "libQt6Designer", "/translations/",
          "opengl32sw.dll",  # draws without a graphics card, for OpenGL only; ium windows use Direct3D, which has its own way
          "qdirect2d.dll", "Qt/labs", "Qt6Labs", "QtQuick/Pdf", "QtQuick/Scene", "QtQuick/Timeline",
          # Ready-made looks for buttons and lists. The file dialogs need the plain one, called Basic
          *(f"{where}{style}" for style in ("FluentWinUI3", "Imagine", "Material", "Universal", "Fusion", "Windows") for where in ("QtQuick/Controls/", "Qt6QuickControls2")),
          "QtQuick/NativeStyle", "Qt6QuickNativeStyle",
          # Encrypted connections through Qt: the engine reads its updates with Python, which brings its own
          "qopensslbackend", "libcrypto-3-x64", "libssl-3-x64")
NOT_SHIPPED = {"tkinter", "_tkinter", "turtle", "turtledemo", "idlelib", "test", "lib2to3", "ensurepip", "venv", "distutils", "msilib", "pydoc_data", "antigravity", "this"}


def standard_library() -> list[str]:
    from PyInstaller.utils.hooks import collect_submodules

    found = []
    for name in sorted(sys.stdlib_module_names - NOT_SHIPPED):
        try:
            spec = find_spec(name)
        except (ImportError, ValueError):
            continue
        if spec is None:  # another system's
            continue
        found.append(name)
        if spec.submodule_search_locations:
            found += [n for n in collect_submodules(name, on_error="ignore") if not NOT_SHIPPED & set(n.split(".")) and ".test" not in n]
    return found


def build(module_id: str, here: str, extra: tuple[str, ...] = (), datas: tuple = (), binaries: tuple = ()) -> None:
    """here: SPECPATH, the module's `packaging` folder. extra: more imports the program can offer (Corium: what its guests need)."""
    from PyInstaller.building.api import COLLECT, EXE, PYZ
    from PyInstaller.building.build_main import Analysis

    folder = Path(here).resolve()
    package = folder.parent / "src" / module_id
    manifest = Manifest.load(package / "module.json")
    engine = Path(__file__).resolve().parent
    needs = [*manifest.needs, *extra]
    if gone := missing(needs):
        raise SystemExit(f"{manifest.name} needs {', '.join(gone)}, which is not installed here")
    own = [(str(path), str(Path("pack", module_id, path.relative_to(package)).parent)) for path in files(package)]
    a = Analysis(
        [str(folder / "run.py")],
        datas=[*own, *datas, (str(engine / "qml"), "iumkit/qml"), (str(engine / "lang"), "iumkit/lang"),
               (str(folder.parent / "LICENSE"), "."), (str(folder.parent / "THIRD_PARTY.md"), ".")],
        binaries=list(binaries),
        hiddenimports=[*standard_library(), *(f"PySide6.{part}" for part in QT), *(f"iumkit.{p.stem}" for p in engine.glob("*.py") if p.stem not in ("__init__", "packaging")), *needs],
        excludes=[*NOT_SHIPPED, "PyInstaller", "PySide6.QtTest", "PySide6.QtSql", "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtUiTools"],
    )
    keep = lambda entry: not any(part in entry[0].replace("\\", "/") for part in UNUSED)
    a.binaries, a.datas = [e for e in a.binaries if keep(e)], [e for e in a.datas if keep(e)]
    program = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name=manifest.name, console=False, upx=False, icon=str(folder / f"{module_id}.ico"))
    COLLECT(program, a.binaries, a.datas, name=manifest.name, upx=False)
