"""Settings every ium program of this user shares: the look and how updates are handled. One program changes them, the others follow."""

from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QTimer

from .paths import family_root
from .store import Settings, read_json

MODES = ("dark", "light", "auto")          # auto: like Windows
SOURCES = ("wallpaper", "fixed")
UPDATES = ("auto", "ask", "off")
DEFAULTS = {"theme_mode": "dark", "theme_source": "wallpaper", "theme_hue": 230, "updates": "auto", "host_offered": False}
CHOICES = {"theme_mode": MODES, "theme_source": SOURCES, "updates": UPDATES}


class Family(Settings):
    def __init__(self, path: Path | None = None) -> None:
        path = path or family_root() / "family.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        super().__init__(path, DEFAULTS)
        # The file is replaced on every write, so the folder is watched, not the file
        self._watcher = QFileSystemWatcher([str(path.parent)], self)
        self._settle = QTimer(self, singleShot=True, interval=60)
        self._settle.timeout.connect(self.reload)
        self._watcher.directoryChanged.connect(lambda _path: self._settle.start())

    def _fits(self, key: str, value) -> bool:
        if key == "theme_hue":
            return isinstance(value, int) and not isinstance(value, bool) and -1 <= value <= 360  # -1: grey
        return value in CHOICES[key] if key in CHOICES else super()._fits(key, value)

    def reload(self) -> None:
        """Takes over what another program wrote."""
        saved = {k: v for k, v in read_json(self._path, {}).items() if k not in self._defaults or self._fits(k, v)}
        before, self._saved = self._saved, saved
        found = [key for key in self._defaults if before.get(key, self._defaults[key]) != self.get(key)]
        for key in found:
            self.changed.emit(key)
        if found:
            self.valuesChanged.emit()

    def set(self, key: str, value) -> None:
        self.reload()  # the whole file is written: first what others changed in it
        super().set(key, value)
