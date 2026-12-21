"""Closes a small window when something outside it is clicked.

Windows does not always give a new window the focus, and then it never says that the focus was lost either.
So while a window is open the mouse buttons are looked at 60 times a second. Nothing runs while it is closed.
"""

import ctypes
import time

from PySide6.QtCore import QObject, Qt, QTimer

BUTTONS = (1, 2, 4)  # left, right, middle


class OutsideClicks(QObject):
    def __init__(self, window) -> None:
        super().__init__(window)
        from ctypes import wintypes as w

        self._window, self._w = window, w
        u = self._u = ctypes.WinDLL("user32")
        for function, takes, gives in ((u.GetAsyncKeyState, [ctypes.c_int], ctypes.c_short), (u.GetCursorPos, [ctypes.POINTER(w.POINT)], w.BOOL),
                                       (u.WindowFromPoint, [w.POINT], w.HWND), (u.GetAncestor, [w.HWND, w.UINT], w.HWND)):
            function.argtypes, function.restype = takes, gives
        self._down = dict.fromkeys(BUTTONS, False)
        self._opened = 0.0
        self._timer = QTimer(self, interval=16)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._look)

    def start(self) -> None:
        for button in BUTTONS:  # the click that opened the window does not count
            self._down[button] = self._state(button)[0]
        self._opened = time.monotonic()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _state(self, button: int) -> tuple[bool, bool]:
        state = self._u.GetAsyncKeyState(button)
        return bool(state & 0x8000), bool(state & 1)

    def _look(self) -> None:
        clicked = False
        for button in BUTTONS:
            down, pressed = self._state(button)
            clicked |= (down or pressed) and not self._down[button]
            self._down[button] = down
        if not clicked or time.monotonic() - self._opened < 0.15 or not self._window.isVisible():
            return
        point = self._w.POINT()
        self._u.GetCursorPos(ctypes.byref(point))
        if (self._u.GetAncestor(self._u.WindowFromPoint(point), 2) or 0) != int(self._window.view.winId()):
            self._window.clicked_outside()
