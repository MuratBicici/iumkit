"""Small JSON files that survive a crash in the middle of a write."""

import json
import logging
import os
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot

log = logging.getLogger("ium.store")


def read_json(path: Path, default):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as error:
        log.warning("%s could not be read: %s", path.name, error)
        if isinstance(error, ValueError):  # keep the damaged file instead of overwriting it
            try:
                os.replace(path, path.with_name(path.name + ".broken"))
            except OSError:
                pass
        return default
    return data if isinstance(data, type(default)) else default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.flush()
        os.fsync(file.fileno())
    os.replace(temp, path)


class Settings(QObject):
    """Key/value settings with defaults. QML reads `settings.values.<key>`."""

    changed = Signal(str)
    valuesChanged = Signal()

    def __init__(self, path: Path, defaults: dict) -> None:
        super().__init__()
        self._path, self._defaults = path, defaults
        self._saved: dict = {k: v for k, v in read_json(path, {}).items() if k not in defaults or self._fits(k, v)}

    def _fits(self, key: str, value) -> bool:
        default = self._defaults[key]
        if default is None or isinstance(value, type(default)) and not (isinstance(value, bool) and not isinstance(default, bool)):
            return True
        return isinstance(default, float) and isinstance(value, int) and not isinstance(value, bool)

    def get(self, key: str):
        return self._saved.get(key, self._defaults.get(key))

    def set(self, key: str, value) -> None:
        if key not in self._defaults:
            raise KeyError(key)
        if not self._fits(key, value):
            raise TypeError(f"{key}: {type(value).__name__}")
        if value == self.get(key):
            return
        self._saved[key] = value
        try:
            write_json(self._path, self._saved)
        except OSError as error:
            log.error("Settings could not be saved: %s", error)
        self.changed.emit(key)
        self.valuesChanged.emit()

    def _values(self) -> dict:
        return {**self._defaults, **self._saved}

    values = Property("QVariantMap", _values, notify=valuesChanged)

    @Slot(str, "QVariant")
    def write(self, key: str, value) -> None:
        if hasattr(value, "toVariant"):  # QJSValue
            value = value.toVariant()
        if isinstance(self._defaults.get(key), int) and isinstance(value, float) and value.is_integer():
            value = int(value)  # every JavaScript number arrives as a float
        self.set(key, value)
