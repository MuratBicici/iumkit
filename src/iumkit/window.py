"""Overlay window: covers the screen, closes when another program gets the focus, frees its memory while hidden."""

import ctypes
import gc
import logging
import sys
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QMetaObject, QObject, QRect, QTimer, QUrl, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickWindow

from .outside import OutsideClicks

log = logging.getLogger("ium.window")
HERE = Path(__file__).resolve().parent


def bring_to_front(window) -> None:
    window.raise_()
    window.requestActivate()
    if sys.platform != "win32":
        return
    # Windows stops a background program from taking the focus. It allows it while
    # our input queue is attached to the one of the window in front.
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user.GetForegroundWindow.restype = ctypes.c_void_p
    for function in (user.GetWindowThreadProcessId, user.SetForegroundWindow, user.SetFocus):
        function.argtypes = [ctypes.c_void_p, ctypes.c_void_p] if function is user.GetWindowThreadProcessId else [ctypes.c_void_p]
    front, own = user.GetWindowThreadProcessId(user.GetForegroundWindow(), None), kernel.GetCurrentThreadId()
    attached = front and front != own and user.AttachThreadInput(own, front, True)
    user.SetForegroundWindow(int(window.winId()))
    user.SetFocus(int(window.winId()))
    if attached:
        user.AttachThreadInput(own, front, False)


def trim_memory() -> None:
    gc.collect()
    if sys.platform == "win32":
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetProcessWorkingSetSize.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t]
        kernel.SetProcessWorkingSetSize(kernel.GetCurrentProcess(), ctypes.c_size_t(-1).value, ctypes.c_size_t(-1).value)


class OverlayWindow(QObject):
    """The QML file needs prepare(), dismiss() and focusLost().

    The window itself is made by QML on purpose. A window made from Python asks for Python's lock while it draws,
    and then the drawing thread and the main thread can wait for each other forever.
    """

    hidden = Signal()

    def __init__(self, title: str, qml: Path, context: dict[str, object], trim: bool = True) -> None:
        super().__init__()
        # trim: give the whole process's memory back after closing. Not inside a host, where the process is shared
        self._trims = trim
        self.outside_at = float("-inf")  # when a click outside closed it
        self._watcher: OutsideClicks | None = None
        self._title, self._qml, self._context = title, qml, context  # QML does not keep Python objects alive
        self._engine: QQmlEngine | None = None
        self._component: QQmlComponent | None = None  # has to live as long as the window it made
        self.view: QQuickWindow | None = None
        self.keep_open = False  # while a system dialog is in front

    def load(self) -> bool:
        """The interface is loaded on first use, so a waiting program stays small."""
        if self.view is None:
            self._engine = QQmlEngine(self)
            self._engine.addImportPath(str(HERE / "qml"))
            self._engine.warnings.connect(lambda found: [log.warning("QML: %s", w.toString()) for w in found])
            for name, value in {**self._context, "overlaySource": QUrl.fromLocalFile(str(self._qml))}.items():
                self._engine.rootContext().setContextProperty(name, value)
            component = self._component = QQmlComponent(self._engine, QUrl.fromLocalFile(str(HERE / "qml" / "Overlay.qml")), self._engine)
            self.view = component.create()
            if self.view is None or self.root() is None:
                log.error("The interface could not be loaded: %s", component.errorString())
                self.unload()
                return False
            self.view.setTitle(self._title)
            self.view.setPersistentSceneGraph(False)
            self.view.setPersistentGraphics(False)
            self.view.activeChanged.connect(self._focus_changed)
        return True

    def unload(self) -> None:
        for part in (self.view, self._component, self._engine):  # in this order
            if part is not None:
                part.deleteLater()
                QCoreApplication.sendPostedEvents(part, QEvent.Type.DeferredDelete)  # now, while the Python side still exists
        self.view = self._component = self._engine = None

    def root(self):
        return self.view.property("content") if self.view is not None else None

    def call(self, method: str) -> None:
        QMetaObject.invokeMethod(self.root(), method)

    def isVisible(self) -> bool:
        return self.view is not None and self.view.isVisible()

    def open(self, area: QRect | None = None, **properties) -> bool:
        """Covers the screen with the pointer, or only `area`. The properties are set on the QML root first."""
        if not self.load():
            return False
        screen = QGuiApplication.screenAt(area.center() if area else QCursor.pos()) or QGuiApplication.primaryScreen()
        self.view.setScreen(screen)
        self.view.setGeometry(area or screen.geometry())
        for name, value in properties.items():
            self.root().setProperty(name, value)
        if area and sys.platform == "win32":
            self._watcher = self._watcher or OutsideClicks(self)
            self._watcher.start()
        self.call("prepare")
        self.view.show()
        bring_to_front(self.view)
        QTimer.singleShot(250, self._insist)
        return True

    def _insist(self) -> None:
        if self.isVisible() and not self.view.isActive() and not self.keep_open:
            bring_to_front(self.view)

    def _focus_changed(self) -> None:
        if self.isVisible() and not self.view.isActive():
            self.clicked_outside()

    def clicked_outside(self) -> None:
        if self.isVisible() and not self.keep_open:
            was = self._active()
            self.call("focusLost")
            # Remembered only when this click really closed it: a click while it is already closing,
            # or one it ignores while opening, must still reach the bar piece or tray icon under it
            if was is not False and self._active() is not True:
                self.outside_at = time.monotonic()

    def _active(self) -> bool | None:
        root = self.root()
        return root.property("active") if root is not None else None

    def withdraw(self) -> None:
        if self.view is None:
            return
        if self._watcher:
            self._watcher.stop()
        self.view.hide()
        self.view.releaseResources()
        self.hidden.emit()
        QTimer.singleShot(1500, self._trim)

    def _trim(self) -> None:
        if self._engine is not None and not self.isVisible():
            self._engine.collectGarbage()
            if self._trims:
                trim_memory()
