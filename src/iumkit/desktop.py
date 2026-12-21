"""What is on the Windows desktop."""

import ctypes
import os
import sys


def same_file(a: str, b: str) -> bool:
    return bool(a and b) and os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def current_wallpaper() -> str:
    if sys.platform != "win32":
        return ""
    buffer = ctypes.create_unicode_buffer(1024)
    return buffer.value if ctypes.WinDLL("user32").SystemParametersInfoW(0x73, 1024, buffer, 0) else ""


def light_taskbar() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return bool(winreg.QueryValueEx(key, "SystemUsesLightTheme")[0])
    except OSError:
        return False
