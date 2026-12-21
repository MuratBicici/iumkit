"""The palette shared by every ium module. One module writes it, the others follow."""

import logging
import re
from pathlib import Path

from PySide6.QtCore import Property, QFileSystemWatcher, QObject, QRunnable, QThreadPool, QTimer, Signal

from . import palette
from .desktop import current_wallpaper, same_file
from .palette import DEFAULT, KEYS
from .paths import family_root
from .store import read_json, write_json

log = logging.getLogger("ium.theme")


class _Sample(QRunnable):
    class Signals(QObject):
        done = Signal(str, object)

    def __init__(self, path: str) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.path, self.signals = path, _Sample.Signals()

    def run(self) -> None:
        try:
            colors = palette.from_file(self.path)
        except Exception:
            log.exception("The wallpaper could not be read")
            colors = None
        self.signals.done.emit(self.path, colors)


class Theme(QObject):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._path = family_root() / "palette.json"
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._source = ""
        self._sampling: _Sample | None = None
        self._colors = self._read()
        # The file is replaced on every write, so the folder is watched, not the file
        self._watcher = QFileSystemWatcher([str(self._path.parent)], self)
        self._settle = QTimer(self, singleShot=True, interval=60)
        self._settle.timeout.connect(self.reload)
        self._watcher.directoryChanged.connect(lambda _path: self._settle.start())

    def _read(self) -> dict[str, str]:
        data = read_json(self._path, {})
        self._source = str(data.get("source", ""))
        return {key: data[key] if re.fullmatch(r"#[0-9a-fA-F]{6}", str(data.get(key, ""))) else DEFAULT[key] for key in KEYS}

    def reload(self) -> None:
        self._use(self._read())

    def publish(self, colors: dict[str, str], source: str = "") -> None:
        self._source = source
        self._use({key: colors[key] for key in KEYS})
        write_json(self._path, {**self._colors, "source": source})

    def follow_wallpaper(self) -> None:
        """For modules that do not change the wallpaper themselves: take its colours unless somebody already did."""
        shown = current_wallpaper()
        if self._sampling or not shown or same_file(shown, self._source) or not Path(shown).is_file():
            return
        self._sampling = _Sample(shown)
        self._sampling.signals.done.connect(self._sampled)
        QThreadPool.globalInstance().start(self._sampling)

    def _sampled(self, path: str, colors: dict | None) -> None:
        job = self._sampling
        QTimer.singleShot(0, lambda: job)  # its signal is still being delivered
        self._sampling = None
        self.publish(colors or self._colors, path)

    def _use(self, colors: dict[str, str]) -> None:
        if colors != self._colors:
            self._colors = colors
            self.changed.emit()

    colors = Property("QVariantMap", lambda self: self._colors, notify=changed)
