"""Everything a module needs around its own window: one running copy, messages from the command line, logs."""

import faulthandler
import logging
import logging.handlers
import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QTimer, Signal
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from . import __version__, autostart, launch, packs, registry
from .manifest import Manifest, ManifestError, engine_fits
from .paths import WINDOWS, module_root, portable_root

log = logging.getLogger("ium.app")
SETTLED = 10_000  # a new version that has run this long is a good one
PATIENCE = 8000   # ms: a copy that is still starting does not read before its event loop runs, on a busy computer that takes seconds
_again = ""  # the command to start again with


def launch_command(manifest: Manifest, *arguments: str) -> str:
    """Command line that starts this module again, for the Run key and similar."""
    program = f'"{sys.executable}"' if getattr(sys, "frozen", False) else f'"{sys.executable}" -m {manifest.id}'
    return " ".join([program, *arguments])


def restart(app: QApplication, command: str = "wait") -> None:
    """Ends the program and starts it again with `command`: a new version is there."""
    global _again
    _again = command
    # Not inside the click that asked: Qt ends the program when the button goes away while its click is being handled
    QTimer.singleShot(0, app, app.quit)


def restarting() -> bool:
    """The program is ending only to start again with a new version."""
    return bool(_again)


class Instance(QObject):
    """Keeps one copy running and passes commands to it."""

    received = Signal(str)

    def __init__(self, module_id: str, folder: Path) -> None:
        super().__init__()
        user = "".join(c for c in os.environ.get("USERNAME") or os.environ.get("USER") or "user" if c.isalnum())
        self.name = f"ium-{module_id}-{user}" + (f"-{abs(hash_text(str(folder))):x}" if os.environ.get("IUM_HOME") or portable_root() else "")
        self._lock = QLockFile(str(folder / "running.lock"))
        self._lock.setStaleLockTime(0)
        self._server: QLocalServer | None = None
        self._open: list = []
        # Sockets are read and deleted from this timer, never from inside their own signals: that could crash on Windows
        self._reader = QTimer(self, interval=4)
        self._reader.timeout.connect(self._read)

    def send(self, command: str) -> bool:
        """True: the running copy has the command. It waits until that copy reads, so not for a thread that draws (see `send` below)."""
        return send(self.name, command)

    def tell(self, command: str) -> bool:
        """Like send, also when the other copy has only just been started and does not listen yet. False: there is none."""
        deadline = time.monotonic() + PATIENCE / 1000
        while not self.send(command):
            if self._lock.tryLock(0):
                self._lock.unlock()
                return False
            if time.monotonic() > deadline:
                log.error("Another copy is running but does not answer")
                return False
            time.sleep(0.05)
        return True

    def claim_quietly(self) -> bool:
        """For a host: takes the module's place unless a copy of its own runs. That one is not spoken to, so nothing is waited for."""
        return self._lock.tryLock(0) and self._listen()

    def claim(self, command: str) -> bool:
        """True: we are the running copy. False: another one has taken the command."""
        deadline = time.monotonic() + 5
        while not self.send(command):
            if self._lock.tryLock(50):
                break
            if time.monotonic() > deadline:
                log.error("Another copy is running but does not answer")
                return False
            time.sleep(0.1)
        else:
            return False
        return self._listen()

    def _listen(self) -> bool:
        QLocalServer.removeServer(self.name)
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._connected)
        if not self._server.listen(self.name):
            log.error("Could not listen for commands: %s", self._server.errorString())
        return True

    def _connected(self) -> None:
        while (socket := self._server.nextPendingConnection()) is not None:
            self._open.append((socket, bytearray(), time.monotonic()))
        if self._open:
            self._reader.start()

    def _read(self) -> None:
        commands = []
        for entry in list(self._open):
            socket, data, started = entry
            gone = socket.state() == QLocalSocket.LocalSocketState.UnconnectedState
            if socket.bytesAvailable():
                data.extend(bytes(socket.readAll().data()))
            if b"\n" in data or gone or len(data) > 4096 or time.monotonic() - started > 2:
                self._open.remove(entry)
                socket.deleteLater()
                commands.append(bytes(data[:4096]).decode("utf-8", "ignore").strip())
        if not self._open:
            self._reader.stop()
        for command in commands:
            if command:
                self.received.emit(command)

    def release(self) -> None:
        if self._server:
            self._server.close()
        self._lock.unlock()


def send(name: str, command: str, patience: int = PATIENCE) -> bool:
    """To the copy that listens as `name`. Any thread may do it."""
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(400):
        return False
    socket.write(command.encode() + b"\n")
    socket.flush()
    end = time.monotonic() + patience / 1000
    while socket.bytesToWrite():  # gone too early, what is not read yet would be lost
        left = round((end - time.monotonic()) * 1000)
        if left <= 0 or not socket.waitForBytesWritten(left):
            return False
    socket.disconnectFromServer()
    return True


def hash_text(text: str) -> int:
    value = 5381
    for char in text:
        value = (value * 33 + ord(char)) & 0xFFFFFFFF
    return value


def run(manifest: Manifest, start: Callable[[QApplication, Instance], Callable[[str], None]]) -> int:
    """Starts a module. `start` builds it and returns the function that handles commands."""
    folder = module_root(manifest.id)
    handler = logging.handlers.RotatingFileHandler(folder / f"{manifest.id}.log", maxBytes=200_000, backupCount=1, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.excepthook = lambda *error: log.critical("Unexpected error", exc_info=error)
    crash = open(folder / "crash.log", "a", encoding="utf-8")  # noqa: SIM115  (must stay open to be written during a crash)
    faulthandler.enable(crash)
    if not engine_fits(manifest.engine, __version__):
        raise ManifestError(f"{manifest.name} needs engine {manifest.engine}, this is {__version__}")

    pack = str(launch.current.root) if launch.current else ""
    if "--register" in sys.argv:  # an installer: a host such as Corium may use the module without its ever having been started
        registry.register(manifest, sys.executable, pack, always=True)
        return 0
    command = next((c for c in (*manifest.commands, "quit") if f"--{c}" in sys.argv), "wait" if "--wait" in sys.argv else manifest.commands[0])
    surface = QSurfaceFormat.defaultFormat()
    surface.setAlphaBufferSize(8)
    QSurfaceFormat.setDefaultFormat(surface)
    if WINDOWS:  # its own taskbar and tray identity instead of "Python"
        import ctypes

        ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(f"ium.{manifest.id}"))
    app = QApplication(sys.argv)
    app.setApplicationName(manifest.name)
    app.setApplicationVersion(manifest.version)
    app.setQuitOnLastWindowClosed(False)

    instance = Instance(manifest.id, folder)
    if command == "quit":
        instance.tell("quit")
        return 0
    if not instance.claim(command):
        return 0
    registry.register(manifest, sys.executable, pack)
    handle = start(app, instance)

    def dispatch(text: str) -> None:
        if text == "quit":
            app.quit()
        elif text in manifest.commands:
            handle(text)

    instance.received.connect(dispatch)
    log.info("%s %s is ready", manifest.name, manifest.version)
    QTimer.singleShot(0, lambda: dispatch(command))
    if launch.current:
        QTimer.singleShot(SETTLED, lambda: packs.settled(launch.current))
        # Only a program that runs on its own gets here. A module that a host has taken in has no entry left to move
        QTimer.singleShot(SETTLED, lambda: autostart.move(manifest.name, launch_command(manifest, "--wait")))
    code = app.exec()
    instance.release()
    if _again:
        arguments = [] if getattr(sys, "frozen", False) else ["-m", manifest.id]
        subprocess.Popen([sys.executable, *arguments, f"--{_again}"], close_fds=True)
    logging.shutdown()
    return code
