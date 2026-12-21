"""System-wide shortcuts such as Ctrl+Alt+W."""

import ctypes
import logging
import sys
import threading

from PySide6.QtCore import QObject, Signal

log = logging.getLogger("ium.hotkey")
MODIFIERS = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
NAMED = {"space": 0x20, "tab": 0x09, "enter": 0x0D, "home": 0x24, "end": 0x23, "insert": 0x2D, "pageup": 0x21, "pagedown": 0x22,
         **{f"f{n}": 0x6F + n for n in range(1, 13)}}


def parse(text: str) -> tuple[int, int] | None:
    """'ctrl+alt+w' -> (modifier bits, key code). None when it is not a usable shortcut."""
    parts = [part.strip().lower() for part in text.split("+")]
    if len(parts) < 2 or any(part not in MODIFIERS for part in parts[:-1]) or len(set(parts)) != len(parts):
        return None
    key = parts[-1]
    code = NAMED.get(key) or (ord(key.upper()) if len(key) == 1 and key.isascii() and key.isalnum() else None)
    if code is None or parts[:-1] == ["shift"]:  # Shift+A alone would swallow normal typing
        return None
    return sum(MODIFIERS[part] for part in parts[:-1]), code


class Hotkey(QObject):
    """One shortcut. It runs in its own thread because Windows posts the message to the thread that registered it."""

    pressed = Signal()
    failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._thread: threading.Thread | None = None
        self._thread_id = 0

    def use(self, text: str) -> bool:
        self.release()
        parsed = parse(text) if text else None
        if text and parsed is None:
            return False
        if parsed and sys.platform == "win32":
            ready = threading.Event()
            self._thread = threading.Thread(target=self._run, args=(*parsed, text, ready), daemon=True, name="hotkey")
            self._thread.start()
            ready.wait(1)
        return True

    def _run(self, modifiers: int, key: int, text: str, ready: threading.Event) -> None:
        from ctypes import wintypes

        user = ctypes.WinDLL("user32")
        message = wintypes.MSG()
        user.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # creates the queue, so release() can always reach it
        self._thread_id = ctypes.WinDLL("kernel32").GetCurrentThreadId()
        registered = user.RegisterHotKey(None, 1, modifiers | 0x4000, key)  # 0x4000: no repeat while held
        ready.set()
        if not registered:
            log.warning("%s is used by another program", text)
            self.failed.emit(text)
            return
        while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == 0x0312:
                self.pressed.emit()
        user.UnregisterHotKey(None, 1)

    def release(self) -> None:
        if self._thread and self._thread.is_alive():
            ctypes.WinDLL("user32").PostThreadMessageW(self._thread_id, 0x0012, 0, 0)
            self._thread.join(1)
        self._thread = None
