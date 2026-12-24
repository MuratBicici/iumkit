"""What every module has around its own work: settings, languages, colours, tray icon, shortcut and one window.

A module runs on its own, or inside a host such as Corium. Inside a host it has no tray icon of its own,
shares the host's colours and leaves starting with Windows to the host.
"""

import logging
import time
from pathlib import Path
from typing import ClassVar, Protocol

from PySide6.QtCore import Property, QObject, QRect, QRectF, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from . import app, autostart, launch, offer, updates
from .hotkey import Hotkey, parse
from .i18n import I18n
from .manifest import Manifest
from .paths import WINDOWS, module_root
from .store import Settings
from .theme import Theme
from .window import OverlayWindow, trim_memory

UNLOAD_AFTER = 120_000
log = logging.getLogger("ium.module")


class Host(Protocol):
    """What a host gives the modules it runs: its colours. A host may also have `neighbour(module_id)`, the other module it runs
    with that id or None; modules reach it through `Module.neighbour`, which works with hosts that do not have it. And it may have
    `manifest` and `show_settings()`: the modules' settings then say who looks after the look and the updates, and lead there."""

    theme: Theme


class System(QObject):
    """Start with Windows, the shortcut, the updates and the host, as the settings page sees them."""

    changed = Signal()

    def __init__(self, manifest: Manifest, settings: Settings, hotkey: Hotkey, hosted: bool = False, host: Host | None = None,
                 updates: QObject | None = None, offer: QObject | None = None) -> None:
        super().__init__()
        self._manifest, self._settings, self._hotkey, self._taken, self._hosted = manifest, settings, hotkey, False, hosted
        self._host, self._updates, self._offer = host, updates, offer
        hotkey.failed.connect(self._failed)
        self.start()

    def start(self) -> None:
        self._taken = False
        self._hotkey.use(self._settings.get("shortcut"))

    def _failed(self, _text: str) -> None:
        self._taken = True
        self.changed.emit()

    name = Property(str, lambda self: self._manifest.name, constant=True)
    version = Property(str, lambda self: self._manifest.version, constant=True)
    shortcutTaken = Property(bool, lambda self: self._taken, notify=changed)
    hosted = Property(bool, lambda self: self._hosted, constant=True)  # then the host starts with Windows, not the module
    hostName = Property(str, lambda self: self._host.manifest.name if self._host and hasattr(self._host, "show_settings") else "", constant=True)
    updates = Property(QObject, lambda self: self._updates, constant=True)  # None inside a host, which looks after them
    offer = Property(QObject, lambda self: self._offer, constant=True)  # the way to a host, for a module on its own; else None
    autostart = Property(bool, lambda self: autostart.enabled(self._manifest.name), notify=changed)

    @Slot(bool)
    def setAutostart(self, on: bool) -> None:
        autostart.enable(self._manifest.name, app.launch_command(self._manifest, "--wait") if on else None)
        self.changed.emit()

    @Slot()
    def openHost(self) -> None:
        """The host's settings, where the look and the updates of all its modules are."""
        if self.hostName:
            QTimer.singleShot(0, self._host.show_settings)  # not inside the click that closes this window

    @Slot(str, result=bool)
    def setShortcut(self, text: str) -> bool:
        if text and parse(text) is None:
            return False
        self._settings.set("shortcut", text)
        self.start()
        self.changed.emit()
        return True


class PieceLink(QObject):
    """What a bar piece calls on its module. In QML: `module.open("show", x, y, width, height)` with the piece's place on the screen."""

    def __init__(self, module: "Module") -> None:
        super().__init__()
        self._module = module

    name = Property(str, lambda self: self._module.manifest.name, constant=True)
    icon = Property(QUrl, lambda self: QUrl.fromLocalFile(str(self._module.folder / self._module.manifest.icon)), constant=True)

    @Slot(str, float, float, float, float)
    def open(self, command: str, x: float, y: float, width: float, height: float) -> None:
        self._module.open_at(command, QRectF(x, y, width, height).toAlignedRect())


class Module(QObject):
    """A module fills in `defaults`, `menu` and `context()`, and calls `closed()` when its interface has finished closing."""

    defaults: ClassVar[dict] = {}
    menu: tuple = (("tray_open", "show"), ("settings", "settings"))
    qml = "Main.qml"
    trims: ClassVar[bool] = True  # gives the process's memory back after closing; a host sets False, its process is shared

    def __init__(self, qt, manifest: Manifest, folder: Path, host: Host | None = None) -> None:
        super().__init__()
        self.qt, self.manifest, self.folder, self.host = qt, manifest, folder, host
        self.settings = Settings(module_root(manifest.id) / "settings.json", {"language": "auto", "shortcut": "", "welcomed": False, **self.defaults})
        self.i18n = I18n(folder / "lang", self.settings.get("language"))
        self.theme = host.theme if host else Theme()
        self.hotkey = Hotkey()
        self.hotkey.pressed.connect(lambda: self.handle("show"))
        self.updates = updates.Updates(self.theme.family, self.update_subjects, self.renew) if host is None else None
        # A host has nothing to be offered. What it can run has an `entry`
        self.offer = offer.HostOffer(manifest.id, manifest.name, self.theme.family, {"theme": self.theme, "i18n": self.i18n},
                                     lambda: launch.current is not None) if host is None and manifest.entry else None
        self.system = System(manifest, self.settings, self.hotkey, hosted=host is not None, host=host, updates=self.updates, offer=self.offer)
        self.window: OverlayWindow | None = None
        self._trims = host is None and self.trims
        self._pending: tuple[str, QRect | None] | None = None  # a command (and its bar piece) that came while the window was closing
        self.anchor: QRect | None = None  # the bar piece that opened the window, in screen coordinates; area() may use it
        self.link = PieceLink(self)
        self._unload_timer = QTimer(self, singleShot=True, interval=UNLOAD_AFTER)
        self._unload_timer.timeout.connect(self._unload)
        self.settings.changed.connect(lambda key: self.i18n.use(self.settings.get("language")) if key == "language" else None)
        self.tray: QSystemTrayIcon | None = None
        if host is None:
            self._make_tray()
            self.updates.found.connect(self._updates_found)

    # --- for the module to fill in ---
    def context(self) -> dict[str, object]:
        """What the interface can talk to, besides theme, i18n, settings and system."""
        return {}

    def area(self, command: str) -> tuple:
        """(rectangle, root properties) of the window. None covers the screen."""
        return None, {}

    def opened(self) -> None:
        pass

    # --- bar ---
    def piece_context(self) -> dict[str, object]:
        """What the module's bar pieces can talk to: the same as its window, and `module` to open it under the piece."""
        return {**self.context(), "theme": self.theme, "i18n": self.i18n, "settings": self.settings, "system": self.system, "module": self.link}

    def open_at(self, command: str, anchor: QRect) -> None:
        """Runs a command for a bar piece at `anchor`."""
        self.anchor = anchor
        try:
            self.handle(command)
        finally:
            self.anchor = None

    # --- other modules ---
    def neighbour(self, module_id: str) -> object | None:
        """The module with that id if the same host runs it, else None (also when running alone). Ask each time: modules come and go."""
        find = getattr(self.host, "neighbour", None)
        return find(module_id) if find and module_id != self.manifest.id else None

    # --- updates, for a module on its own; a host does this for the modules it runs ---
    def update_subjects(self) -> list[updates.Subject]:
        m = self.manifest
        return [updates.Subject(m.id, m.name, m.version, m.update, packed=launch.current is not None)]

    def renew(self, _module_id: str, now: bool) -> bool:
        """Starts again with the newest version, but not under the user's hands. Whoever asked for it with the window open gets it back."""
        is_open = self.window is not None and self.window.isVisible()
        if not now and is_open:
            return False
        commands = self.manifest.commands
        app.restart(self.qt, "wait" if not is_open else "settings" if "settings" in commands else commands[0])
        return True

    def update_words(self, names: list[str]) -> str:
        """Short enough for a card: more than two names would be cut in the middle."""
        return self.i18n.text("update_found", names=", ".join(names)) if len(names) < 3 else self.i18n.text("update_found_many", count=len(names))

    def _updates_found(self, names: list[str]) -> None:
        if self.tray:
            self.tray.showMessage(self.manifest.name, self.update_words(names), self.tray.icon(), 6000)

    # --- tray ---
    def _make_tray(self) -> None:
        icon = QIcon(str(self.folder / self.manifest.icon))
        self.qt.setWindowIcon(icon)
        self._menu = QMenu()
        self._actions = {}
        for key, command in (*self.menu, ("tray_quit", "")):
            if key in ("settings", "tray_quit"):
                self._menu.addSeparator()
            action = QAction(self._menu)
            action.triggered.connect((lambda _c=False, command=command: self.handle(command)) if command else (lambda _c=False: self.qt.quit()))
            self._menu.addAction(action)
            self._actions[key] = action
        self.tray = QSystemTrayIcon(icon)
        self.tray.setToolTip(self.manifest.name)
        self.tray.setContextMenu(self._menu)
        self.tray.activated.connect(lambda reason: self.handle("show") if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.i18n.changed.connect(self._texts)
        self._texts()
        self.tray.show()

    def _texts(self) -> None:
        for key, action in self._actions.items():
            action.setText(self.i18n.text(key))

    # --- window ---
    def handle(self, command: str) -> None:
        if command != "settings" and self.window and time.monotonic() - self.window.outside_at < 0.4:
            # The click on the tray icon or a bar piece has just closed the window as a click outside it.
            # Only that one click is ignored: quick clicks after it are meant.
            self.window.outside_at = float("-inf")
            return
        if self.window and self.window.isVisible():
            if command == "settings":
                self.window.root().setProperty("panel", "settings")
            elif self.window.root().property("active") is False:
                self._pending = (command, self.anchor)  # it is closing: opened again as soon as it has closed, so no press is lost
            else:
                self.window.call("dismiss")
            return
        self._pending = None
        self._unload_timer.stop()
        if self.window is None:
            self.window = OverlayWindow(self.manifest.name, self.folder / "qml" / self.qml, {
                **self.context(), "theme": self.theme, "i18n": self.i18n, "settings": self.settings, "system": self.system}, trim=self._trims)
        area, properties = self.area(command)
        if not self.window.open(area, **properties):
            return
        if command == "settings":
            self.window.root().setProperty("panel", "settings")
        self.opened()

    @Slot()
    def closed(self) -> None:
        if self.window:
            self.window.withdraw()
        self._unload_timer.start()
        if self._pending:
            (command, anchor), self._pending = self._pending, None
            # not inside the closing animation that called us
            QTimer.singleShot(0, lambda: self.open_at(command, anchor) if anchor is not None else self.handle(command))
        if not self.settings.get("welcomed"):
            self.settings.set("welcomed", True)
            shortcut = " + ".join(p.capitalize() for p in self.settings.get("shortcut").split("+")) if WINDOWS else ""
            if shortcut and not self.system.shortcutTaken and self.tray:
                self.tray.showMessage(self.manifest.name, self.i18n.text("still_here", name=self.manifest.name, shortcut=shortcut), self.tray.icon(), 6000)
        elif self.offer:  # not together with the greeting: one word at a time
            self.offer.look()

    def dialog(self, is_open: bool) -> None:
        if self.window:
            self.window.keep_open = is_open

    def _unload(self) -> None:
        """Nobody looked at the window for a while: give the interface's memory back."""
        if self.window and not self.window.isVisible():
            self.window.unload()
            if self._trims:
                QTimer.singleShot(500, trim_memory)

    def stop(self) -> None:
        if self.updates:
            self.updates.stop()
        if self.offer:
            self.offer.close_now()
        if self.tray:
            self.tray.hide()
        self.hotkey.release()
        if self.window:
            self.window.unload()


def run(module: type[Module], folder: Path) -> int:
    manifest = Manifest.load(folder / "module.json")
    keep = []

    def start(qt, _instance):
        made = module(qt, manifest, folder)
        keep.append(made)
        qt.aboutToQuit.connect(made.stop)
        updates.tidy()
        made.updates.start()
        return made.handle

    return app.run(manifest, start)
