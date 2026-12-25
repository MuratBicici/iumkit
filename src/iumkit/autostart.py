"""Start with Windows, for the current user only.

A task of the Task Scheduler that waits for this user's sign-in: it runs together with the desktop. The Run key, where these programs
used to be, is worked off one entry after another and only half a minute later; it stays as the way out where no task can be made.
Nobody has to be an administrator for a sign-in task of his own, as long as the trigger names him (MS-TSCH 3.2.5.1.1).
"""

import contextlib
import ctypes
import logging
import os
import sys
import threading
from ctypes import POINTER, Structure, byref, c_int, c_long, c_uint32, c_void_p, c_wchar_p
from typing import Self

log = logging.getLogger("ium.autostart")
KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"  # what Task Manager's Startup page switches
_turn = threading.Lock()  # the move of an old entry runs beside the settings page


def _trial() -> bool:
    """With a data folder of its own a program is being tried: it leaves the task alone, which starts the real one."""
    return bool(os.environ.get("IUM_HOME"))


# Priority 4: with the default 7 Windows gives a task little processor time, slow disk access and memory that is taken back first.
# PT0S: no time limit, the default ends a task after three days. No IdleSettings: battery saver holds back a task that has them.
TASK = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>{about}</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{user}</UserId>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{user}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>4</Priority>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{program}</Command>
      <Arguments>{arguments}</Arguments>
    </Exec>
  </Actions>
</Task>
"""


def enabled(name: str) -> bool:
    """False too when the user has switched it off in Task Manager or in the Task Scheduler."""
    if sys.platform != "win32":
        return False
    return bool(_run_value(name)) and not switched_off(name) or _task_enabled(name)


def enable(name: str, command: str | None) -> None:
    """None turns it off."""
    if sys.platform != "win32":
        return
    with _turn:
        if command is None:
            _set_run_value(name, None)
            _delete_task(name)
            return
        if _make_task(name, command):
            _set_run_value(name, None)  # after the task: twice does no harm, a second copy only says hello to the first
        else:
            _set_run_value(name, command)
        _forget_switch(name)  # asked for now, whatever Task Manager was told before


def switched_off(name: str) -> bool:
    """The user has switched the Run entry off in Task Manager."""
    data = _read(APPROVED, name) if sys.platform == "win32" else None
    return bool(data) and isinstance(data, bytes) and bool(data[0] & 1)


def move(name: str, command: str) -> threading.Thread | None:
    """For an installed program that has started: a Run entry from an earlier version becomes a task, beside the start.
    An entry that was switched off, or that starts another copy, is left as it is. Where no task can be made nothing changes."""
    if sys.platform != "win32" or _trial():
        return None
    old = _run_value(name)
    if not old or switched_off(name) or _split(old)[0].casefold() != _split(command)[0].casefold():
        return None
    thread = threading.Thread(target=_move, args=(name, command), name="autostart", daemon=True)
    thread.start()
    return thread


def _move(name: str, command: str) -> None:
    with _turn:
        if _run_value(name) and _make_task(name, command):  # the settings may have switched it off meanwhile
            _set_run_value(name, None)
            log.info("%s starts with the sign-in now, not from the Run key", name)


def _split(command: str) -> tuple[str, str]:
    """The program and its arguments."""
    program, _, rest = command[1:].partition('"') if command.startswith('"') else command.partition(" ")
    return program, rest.strip()


def task_name(name: str) -> str:
    """One per user: they all lie in one folder, and nobody may see or replace another user's."""
    return f"{name}-{_sid()}"


def _plain(text: str) -> str:  # not xml.sax.saxutils: it brings Python's network parts along, at every start
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def task_xml(name: str, command: str, user: str) -> str:
    program, arguments = _split(command)
    return TASK.format(about=_plain(f"Starts {name} when you sign in. {name}'s settings switch it on and off."), user=_plain(user),
                       program=_plain(program), arguments=_plain(arguments))


# --- the Run key ---
def _read(path: str, name: str) -> object | None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def _run_value(name: str) -> str:
    value = _read(KEY, name)
    return value if isinstance(value, str) else ""


def _set_run_value(name: str, command: str | None) -> None:
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
        if command:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)
        else:
            with contextlib.suppress(FileNotFoundError):
                winreg.DeleteValue(key, name)


def _forget_switch(name: str) -> None:
    import winreg

    with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED, 0, winreg.KEY_SET_VALUE) as key:
        winreg.DeleteValue(key, name)


# --- the task ---
def _task_enabled(name: str) -> bool:
    if _trial():
        return False
    try:
        with _Folder() as folder:
            return folder.enabled(task_name(name))
    except OSError as error:
        if not _missing(error):
            log.warning("The Task Scheduler does not answer: %s", error)
        return False


def _make_task(name: str, command: str) -> bool:
    if _trial():
        return False
    try:
        with _Folder() as folder:
            folder.register(task_name(name), task_xml(name, command, _sid()), CREATE_OR_UPDATE)
        return True
    except OSError as error:
        log.warning("No sign-in task for %s, it uses the Run key: %s", name, error)
        return False


def _delete_task(name: str) -> None:
    if _trial():
        return
    try:
        with _Folder() as folder:
            folder.delete(task_name(name))
    except OSError as error:
        if not _missing(error):
            log.warning("The sign-in task of %s could not be removed: %s", name, error)


def _missing(error: OSError) -> bool:
    return getattr(error, "winerror", None) in (2, 3, -2147024894, -2147024893)  # file or path not found, also as an HRESULT


# --- Windows: the Task Scheduler's COM interfaces (taskschd.h), only the calls that are needed ---
VALIDATE_ONLY, CREATE_OR_UPDATE, INTERACTIVE_TOKEN = 0x1, 0x6, 3


class _Guid(Structure):
    _fields_ = (("a", c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8))


class _Variant(Structure):  # always VT_EMPTY here: this user, no password
    _fields_ = (("kind", ctypes.c_uint16), ("_pad", ctypes.c_uint16 * 3), ("_value", c_void_p * 2))


class _Sid(Structure):  # TOKEN_USER
    _fields_ = (("sid", c_void_p), ("attributes", c_uint32), ("_room", ctypes.c_ubyte * 80))


class _Bstr:
    """A string as COM wants it, for one call."""

    def __init__(self, text: str) -> None:
        self._dll = ctypes.WinDLL("oleaut32")
        self._dll.SysAllocStringLen.restype = c_void_p
        self._dll.SysAllocStringLen.argtypes = (c_wchar_p, c_uint32)
        self._dll.SysFreeString.argtypes = (c_void_p,)
        self._text = text

    def __enter__(self) -> c_void_p:
        size = len(self._text.encode("utf-16-le")) // 2
        self._at = c_void_p(self._dll.SysAllocStringLen(self._text, size))
        return self._at

    def __exit__(self, *_error) -> None:
        self._dll.SysFreeString(self._at)


def _call(pointer: c_void_p, slot: int, types: tuple = (), *values) -> None:
    """The method at a place in a COM object's table. Raises OSError with the HRESULT."""
    table = ctypes.cast(pointer, POINTER(POINTER(c_void_p))).contents
    ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *types)(table[slot])(pointer, *values)


def _release(pointer: c_void_p) -> None:
    if pointer:
        table = ctypes.cast(pointer, POINTER(POINTER(c_void_p))).contents
        ctypes.WINFUNCTYPE(c_uint32, c_void_p)(table[2])(pointer)


def _sid() -> str:
    """Who we are, in the form that also survives a new user name."""
    kernel, advapi = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("advapi32", use_last_error=True)
    kernel.GetCurrentProcess.restype = c_void_p
    kernel.CloseHandle.argtypes = kernel.LocalFree.argtypes = (c_void_p,)
    advapi.OpenProcessToken.argtypes = (c_void_p, c_uint32, POINTER(c_void_p))
    advapi.GetTokenInformation.argtypes = (c_void_p, c_int, c_void_p, c_uint32, POINTER(c_uint32))
    advapi.ConvertSidToStringSidW.argtypes = (c_void_p, POINTER(c_void_p))
    token, user, size, text = c_void_p(), _Sid(), c_uint32(), c_void_p()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x8, byref(token)):  # TOKEN_QUERY
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not advapi.GetTokenInformation(token, 1, byref(user), ctypes.sizeof(user), byref(size)):  # TokenUser
            raise ctypes.WinError(ctypes.get_last_error())
        if not advapi.ConvertSidToStringSidW(user.sid, byref(text)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return ctypes.wstring_at(text.value)
        finally:
            kernel.LocalFree(text)
    finally:
        kernel.CloseHandle(token)


class _Folder:
    """The root folder of the Task Scheduler. An own folder would stay behind: the last task to go would have to look for the others."""

    def __enter__(self) -> Self:
        self._ole = ctypes.WinDLL("ole32")
        self._ole.CoCreateInstance.argtypes = (POINTER(_Guid), c_void_p, c_uint32, POINTER(_Guid), POINTER(c_void_p))
        self._ole.CoCreateInstance.restype = ctypes.HRESULT
        self._ole.CoInitializeEx.argtypes = (c_void_p, c_uint32)
        self._ours = self._ole.CoInitializeEx(None, 0x2) >= 0  # an apartment; a thread that has the other kind keeps it
        self._service, self._folder = c_void_p(), c_void_p()
        try:
            service = _Guid(0x0F87369F, 0xA4E5, 0x4CFC, (ctypes.c_ubyte * 8)(0xBD, 0x3E, 0x73, 0xE6, 0x15, 0x45, 0x72, 0xDD))
            wanted = _Guid(0x2FABA4C7, 0x4DA9, 0x4013, (ctypes.c_ubyte * 8)(0x96, 0x97, 0x20, 0xCC, 0x3F, 0xD4, 0x0F, 0x85))
            self._ole.CoCreateInstance(byref(service), None, 1, byref(wanted), byref(self._service))
            _call(self._service, 10, (_Variant,) * 4, *(_Variant() for _ in range(4)))  # ITaskService.Connect: this computer, this user
            with _Bstr("\\") as root:
                _call(self._service, 7, (c_void_p, POINTER(c_void_p)), root, byref(self._folder))  # GetFolder
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_error) -> None:
        _release(self._folder)
        _release(self._service)
        if self._ours:
            self._ole.CoUninitialize()

    def enabled(self, name: str) -> bool:
        task, on = c_void_p(), ctypes.c_short()
        with _Bstr(name) as text:
            _call(self._folder, 13, (c_void_p, POINTER(c_void_p)), text, byref(task))  # GetTask
        try:
            _call(task, 10, (POINTER(ctypes.c_short),), byref(on))  # IRegisteredTask.get_Enabled
        finally:
            _release(task)
        return bool(on.value)

    def delete(self, name: str) -> None:
        with _Bstr(name) as text:
            _call(self._folder, 15, (c_void_p, c_long), text, 0)  # DeleteTask

    def register(self, name: str, xml: str, how: int) -> None:
        task, nothing = c_void_p(), _Variant()
        with _Bstr(name) as title, _Bstr(xml) as text:
            _call(self._folder, 16, (c_void_p, c_void_p, c_long, _Variant, _Variant, c_int, _Variant, POINTER(c_void_p)),  # RegisterTask
                  title, text, how, nothing, nothing, INTERACTIVE_TOKEN, nothing, byref(task))
        _release(task)
