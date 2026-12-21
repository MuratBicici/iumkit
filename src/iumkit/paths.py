"""Where things live on disk."""

import os
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"


def exe_dir() -> Path:
    return Path(sys.executable).resolve().parent


def portable_root() -> Path | None:
    """`data` next to the executable when portable.txt is there, otherwise None."""
    if getattr(sys, "frozen", False) and (exe_dir() / "portable.txt").exists():
        return exe_dir() / "data"
    return None


def family_root() -> Path:
    """Shared by every ium module of this user."""
    if override := os.environ.get("IUM_HOME"):
        return Path(override)
    if root := portable_root():
        return root
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "ium"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "ium"


def module_root(module_id: str) -> Path:
    path = family_root() / module_id
    path.mkdir(parents=True, exist_ok=True)
    return path
