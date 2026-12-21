"""The colours shared by every ium module. One module writes them, the others follow.

Two things decide them: the family's settings (dark, light or like Windows; the wallpaper's colours or one the user picked) and,
for the wallpaper's colours, `palette.json`, which always holds the dark ones.
"""

import logging
import re
from pathlib import Path

from PySide6.QtCore import Property, QFileSystemWatcher, QObject, QRunnable, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

from . import palette
from .desktop import current_wallpaper, same_file
from .family import Family
from .palette import DEFAULT, KEYS
from .paths import family_root
from .store import read_json, write_json

log = logging.getLogger("ium.theme")
HUES = (230, 265, 320, 355, 28, 48, 150, 190, -1)  # the ready-made colours; -1 is grey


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
    """In QML: `theme.colors.<key>`, `theme.light`, and for the settings `theme.mode`, `theme.source`, `theme.hue`, `theme.choose(key, value)`."""

    changed = Signal()
    choicesChanged = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.family = Family()
        self._path = family_root() / "palette.json"
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._source = ""
        self._sampling: _Sample | None = None
        self._picture = self._read()
        self._light = False
        self._dark = self._picture
        self._colors = self._wanted()
        # The file is replaced on every write, so the folder is watched, not the file
        self._watcher = QFileSystemWatcher([str(self._path.parent)], self)
        self._settle = QTimer(self, singleShot=True, interval=60)
        self._settle.timeout.connect(self.reload)
        self._watcher.directoryChanged.connect(lambda _path: self._settle.start())
        self.family.changed.connect(self._chosen)
        if isinstance(QGuiApplication.instance(), QGuiApplication):
            QGuiApplication.styleHints().colorSchemeChanged.connect(self._windows_changed)

    # --- where the colours come from ---
    def _read(self) -> dict[str, str]:
        data = read_json(self._path, {})
        self._source = str(data.get("source", ""))
        return {key: data[key] if re.fullmatch(r"#[0-9a-fA-F]{6}", str(data.get(key, ""))) else DEFAULT[key] for key in KEYS}

    def _windows_light(self) -> bool:
        return isinstance(QGuiApplication.instance(), QGuiApplication) and QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Light

    def _wanted(self) -> dict[str, str]:
        mode = self.family.get("theme_mode")
        self._light = mode == "light" or mode == "auto" and self._windows_light()
        colors = palette.from_hue(self.family.get("theme_hue")) if self.family.get("theme_source") == "fixed" else self._picture
        self._dark = dict(colors)
        return palette.light(colors) if self._light else dict(colors)

    def _apply(self) -> None:
        colors = self._wanted()
        if colors != self._colors:
            self._colors = colors
            self.changed.emit()

    def _chosen(self, key: str) -> None:
        if key.startswith("theme_"):
            self._apply()
            self.choicesChanged.emit()

    def _windows_changed(self, _scheme) -> None:
        self._apply()

    def reload(self) -> None:
        self._picture = self._read()
        self._apply()

    # --- the wallpaper ---
    def publish(self, colors: dict[str, str], source: str = "") -> None:
        """The wallpaper's (dark) colours. They are kept even while the user has picked a colour of their own."""
        self._source = source
        self._picture = {key: colors[key] for key in KEYS}
        self._apply()
        write_json(self._path, {**self._picture, "source": source})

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
        self.publish(colors or self._picture, path)

    # --- for QML ---
    colors = Property("QVariantMap", lambda self: self._colors, notify=changed)
    dark = Property("QVariantMap", lambda self: self._dark, notify=changed)  # also while the look is light: for what lies over pictures
    light = Property(bool, lambda self: self._light, notify=changed)
    mode = Property(str, lambda self: self.family.get("theme_mode"), notify=choicesChanged)
    source = Property(str, lambda self: self.family.get("theme_source"), notify=choicesChanged)
    hue = Property(int, lambda self: self.family.get("theme_hue"), notify=choicesChanged)
    swatches = Property("QVariantList", lambda self: self._swatches(), notify=changed)

    def _swatches(self) -> list[dict]:
        made = [(hue, palette.from_hue(hue)) for hue in HUES]
        return [{"hue": hue, "color": (palette.light(colors) if self._light else colors)["accent"]} for hue, colors in made]

    @Slot(str, "QVariant")
    def choose(self, key: str, value) -> None:
        """key: mode, source or hue. A hue also means a colour of one's own."""
        if key == "hue":
            self.family.write("theme_hue", int(value))
            self.family.set("theme_source", "fixed")
        else:
            self.family.write(f"theme_{key}", value)
