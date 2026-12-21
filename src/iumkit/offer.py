"""The way from single modules to Corium, the host that runs them together.

Somebody who has one ium module and installs another has two programs, each with an engine of its own. Then, once for the whole family
and never again, a small card asks whether Corium should run them together. Whoever says no is not asked again, not with a third
module either; a line in the settings stays. Nothing is downloaded before the click.
"""

import logging
import subprocess
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Property, QCoreApplication, QEvent, QMetaObject, QObject, QRect, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine

from . import registry, updates
from .paths import portable_root

log = logging.getLogger("ium.offer")
HOST_ID, HOST_NAME, REPOSITORY = "corium", "Corium", "MuratBicici/Corium"
BESIDE = "--beside"  # tells the host that it was reached from a module: it starts without its bar
HERE = Path(__file__).resolve().parent
WIDTH, HEIGHT = 420, 172
IDLE, LOOKING, LOADING, INSTALLING, UNPUBLISHED, FAILED = "", "looking", "loading", "installing", "unpublished", "failed"


def companions(module_id: str) -> list[str]:
    """The names of the other modules a host could run. Programs like Framium, which stay on their own, do not count."""
    return [e["name"] for e in registry.siblings(module_id) if e.get("entry") and e["id"] != HOST_ID]


def host_there() -> bool:
    return any(e["id"] == HOST_ID for e in registry.installed())


def install_host(progress: Callable[[float], None], told: Callable[[str], None] = lambda state: None, run=subprocess.run) -> str:
    """Fetches the host's installer, runs it and returns the host's program. For a worker thread. "" when nothing is published."""
    release = updates.find(REPOSITORY, HOST_ID)
    if release is None or release["setup"] is None:
        return ""
    setup = updates.get(REPOSITORY, release["version"], release["setup"], progress)
    told(INSTALLING)
    code = run([str(setup), *updates.SILENT], check=False).returncode
    setup.unlink(missing_ok=True)  # it is not needed twice, and larger than all modules together
    program = next((e["executable"] for e in registry.installed() if e["id"] == HOST_ID), "")
    if code or not program:
        raise updates.UpdateError(f"the installer ended with {code}")
    return program


class HostOffer(QObject):
    """In QML: `system.offer`: available, names, host, state, part, start(). `context` is what the card can talk to."""

    changed = Signal()
    _told = Signal(str)

    def __init__(self, module_id: str, name: str, family, context: dict[str, object], packed: Callable[[], bool]) -> None:
        super().__init__()
        self._id, self._name, self._family, self._context, self._packed = module_id, name, family, context, packed
        self._state, self._part = IDLE, 0.0
        self._jobs = updates.Jobs()
        self._told.connect(self._now)  # from the worker
        self._engine: QQmlEngine | None = None
        self._component: QQmlComponent | None = None
        self.window = None

    # --- when ---
    def _available(self) -> bool:
        """Only installed programs: one from source or on a stick is left alone."""
        return self._packed() and portable_root() is None and not host_there() and bool(companions(self._id))

    available = Property(bool, _available, notify=changed)
    names = Property(str, lambda self: ", ".join([self._name, *companions(self._id)]), notify=changed)
    host = Property(str, lambda self: HOST_NAME, constant=True)
    state = Property(str, lambda self: self._state, notify=changed)
    part = Property(float, lambda self: self._part, notify=changed)

    def look(self) -> None:
        """The module's window has closed."""
        if not self._family.get("host_offered") and self.window is None and self._available():
            QTimer.singleShot(700, self, self.ask)

    def ask(self) -> None:
        if not self._family.get("host_offered"):
            self._family.set("host_offered", True)  # asked is asked, whatever the answer
            self._show()

    # --- yes ---
    @Slot()
    def start(self) -> None:
        if self._state in (LOOKING, LOADING, INSTALLING):
            return
        self._family.set("host_offered", True)
        self._now(LOOKING)
        self._jobs.start(lambda progress: install_host(progress, self._told.emit), self._done, self._progress)

    def _now(self, state: str) -> None:
        self._state = state
        self.changed.emit()

    def _progress(self, part: float) -> None:
        if self._state in (LOOKING, LOADING):
            self._part = part
            self._now(LOADING)

    def _done(self, program: str | None, error: str | None) -> None:
        if error is not None:
            log.warning("%s was not installed: %s", HOST_NAME, error)
        self._now(FAILED if error is not None else IDLE if program else UNPUBLISHED)
        if program:
            log.info("%s is there and takes over", HOST_NAME)
            subprocess.Popen([program, "--show", BESIDE], close_fds=True)  # it asks this program to quit and runs the module itself
            self.leave()

    # --- the card ---
    def _show(self) -> None:
        self._engine = QQmlEngine(self)
        self._engine.addImportPath(str(HERE / "qml"))
        self._engine.warnings.connect(lambda found: [log.warning("QML: %s", w.toString()) for w in found])
        for name, value in {**self._context, "offer": self}.items():
            self._engine.rootContext().setContextProperty(name, value)
        self._component = QQmlComponent(self._engine, QUrl.fromLocalFile(str(HERE / "qml" / "Offer.qml")), self._engine)
        self.window = self._component.create()
        if self.window is None:
            log.error("The card could not be loaded: %s", self._component.errorString())
            self.close_now()
            return
        self.window.gone.connect(self.close_now, Qt.ConnectionType.QueuedConnection)  # not inside the window's own signal
        free = QGuiApplication.primaryScreen().availableGeometry()
        self.window.setGeometry(QRect(free.right() + 1 - WIDTH, free.bottom() + 1 - HEIGHT, WIDTH, HEIGHT))
        self.window.show()
        QMetaObject.invokeMethod(self.window, "arrive")

    def leave(self) -> None:
        if self.window is not None:
            QMetaObject.invokeMethod(self.window, "leave")

    def close_now(self) -> None:
        window, component, engine = self.window, self._component, self._engine
        self.window = self._component = self._engine = None
        if window is not None:
            window.hide()
        for part in (window, component, engine):  # in this order
            if part is not None:
                part.deleteLater()
                QCoreApplication.sendPostedEvents(part, QEvent.Type.DeferredDelete)
