"""Texts in several languages. In QML: `i18n.t.<key>`, which follows a language change by itself."""

import logging
from pathlib import Path

from PySide6.QtCore import Property, QLocale, QObject, Signal

from .store import read_json

log = logging.getLogger("ium.i18n")
HERE = Path(__file__).resolve().parent / "lang"


class I18n(QObject):
    changed = Signal()

    def __init__(self, folder: Path, language: str = "auto", fallback: str = "en") -> None:
        super().__init__()
        own = {path.stem: read_json(path, {}) for path in HERE.glob("*.json")}
        self._texts = {path.stem: {**own.get(path.stem, own["en"]), **read_json(path, {})} for path in sorted(folder.glob("*.json"))}
        if fallback not in self._texts:
            raise FileNotFoundError(f"{fallback}.json is missing in {folder}")
        self._fallback = fallback
        self._language = ""
        self.use(language)

    def use(self, language: str) -> None:
        if language not in self._texts:
            system = QLocale.system().name().split("_")[0]
            language = system if system in self._texts else self._fallback
        if language != self._language:
            self._language = language
            self._current = {**self._texts[self._fallback], **self._texts[language]}
            self.changed.emit()

    def text(self, key: str, **values) -> str:
        text = self._current.get(key)
        if text is None:
            log.warning("Missing text: %s", key)
            return key
        return text.format(**values) if values else text

    t = Property("QVariantMap", lambda self: self._current, notify=changed)
    language = Property(str, lambda self: self._language, notify=changed)
    languages = Property("QVariantList", lambda self: [{"id": k, "name": v.get("_name", k)} for k, v in self._texts.items()], constant=True)
