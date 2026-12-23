"""Win32 integration for the desktop windows, hotkey and startup entry."""

import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import subprocess
import sys
import winreg


def bind(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


user = c.WinDLL("user32", use_last_error=True)
kernel = c.WinDLL("kernel32", use_last_error=True)
shell = c.WinDLL("shcore", use_last_error=True)
ptr = c.c_ssize_t
wndproc = c.WINFUNCTYPE(ptr, w.HWND, w.UINT, c.c_size_t, ptr)
long_suffix = "LongPtrW" if c.sizeof(c.c_void_p) == 8 else "LongW"
set_long = bind(user, "SetWindow" + long_suffix, ptr, w.HWND, c.c_int, ptr)
get_long = bind(user, "GetWindow" + long_suffix, ptr, w.HWND, c.c_int)
call_proc = bind(user, "CallWindowProcW", ptr, ptr, w.HWND, w.UINT, c.c_size_t, ptr)
register = bind(user, "RegisterHotKey", w.BOOL, w.HWND, c.c_int, w.UINT, w.UINT)
unregister = bind(user, "UnregisterHotKey", w.BOOL, w.HWND, c.c_int)
ancestor = bind(user, "GetAncestor", w.HWND, w.HWND, w.UINT)
set_pos = bind(user, "SetWindowPos", w.BOOL, w.HWND, w.HWND,
               c.c_int, c.c_int, c.c_int, c.c_int, w.UINT)
foreground = bind(user, "GetForegroundWindow", w.HWND)
activate = bind(user, "SetForegroundWindow", w.BOOL, w.HWND)
window_at = bind(user, "WindowFromPoint", w.HWND, w.POINT)
key_state = bind(user, "GetAsyncKeyState", c.c_short, c.c_int)
cursor = bind(user, "GetCursorPos", w.BOOL, c.POINTER(w.POINT))
monitor_at = bind(user, "MonitorFromPoint", w.HMONITOR, w.POINT, w.DWORD)
monitor_dpi = bind(shell, "GetDpiForMonitor", c.c_long, w.HMONITOR, c.c_int,
                   c.POINTER(w.UINT), c.POINTER(w.UINT))
create_event = bind(kernel, "CreateEventW", w.HANDLE, c.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR)
create_mutex = bind(kernel, "CreateMutexW", w.HANDLE, c.c_void_p, w.BOOL, w.LPCWSTR)
set_event = bind(kernel, "SetEvent", w.BOOL, w.HANDLE)
wait = bind(kernel, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
close_handle = bind(kernel, "CloseHandle", w.BOOL, w.HANDLE)
find_window = bind(user, "FindWindowW", w.HWND, w.LPCWSTR, w.LPCWSTR)
window_pid = bind(user, "GetWindowThreadProcessId", w.DWORD, w.HWND, c.POINTER(w.DWORD))
allow_foreground = bind(user, "AllowSetForegroundWindow", w.BOOL, w.DWORD)

WINDOW_NAME = "PetalTodo.9F7F6D3B"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "PetalTodo"
MODIFIERS = {"Ctrl": 2, "Alt": 1, "Shift": 4, "Win": 8}
KEYS = tuple("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") + tuple(
    f"F{index}" for index in range(1, 13) if index != 12
)


class MonitorInfo(c.Structure):
    _fields_ = [("size", w.DWORD), ("monitor", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


get_monitor_info = bind(user, "GetMonitorInfoW", w.BOOL, w.HMONITOR, c.POINTER(MonitorInfo))


def enable_dpi():
    bind(user, "SetProcessDpiAwarenessContext", w.BOOL, w.HANDLE)(-4)


def handle(window):
    return ancestor(window.winfo_id(), 2)


def prevent_activation(window_handle):
    set_long(window_handle, -20, get_long(window_handle, -20) | 0x08000080)


def position(window_handle, x, y, width, height):
    set_pos(window_handle, -1, x, y, width, height, 0x0010)


def mouse():
    point = w.POINT()
    cursor(c.byref(point))
    return point


def desktop_at(x, y):
    monitor = monitor_at(w.POINT(x, y), 2)
    info = MonitorInfo()
    info.size = c.sizeof(info)
    if not get_monitor_info(monitor, c.byref(info)):
        raise c.WinError(c.get_last_error())
    horizontal, vertical = w.UINT(96), w.UINT(96)
    monitor_dpi(monitor, 0, c.byref(horizontal), c.byref(vertical))
    work = info.work
    return (work.left, work.top, work.right, work.bottom), horizontal.value


class Instance:
    def __init__(self, startup):
        name = "Local\\" + WINDOW_NAME
        self.event = create_event(None, False, False, name + ".Show")
        if not self.event:
            raise c.WinError(c.get_last_error())
        self.mutex = create_mutex(None, False, name + ".Instance")
        error = c.get_last_error()
        if not self.mutex:
            close_handle(self.event)
            raise c.WinError(error)
        self.primary = error != 183
        if not self.primary and not startup:
            existing = find_window(None, WINDOW_NAME)
            if existing:
                pid = w.DWORD()
                window_pid(existing, c.byref(pid))
                if pid.value:
                    allow_foreground(pid.value)
            set_event(self.event)

    def requested(self):
        return wait(self.event, 0) == 0

    def close(self):
        close_handle(self.mutex)
        close_handle(self.event)


def valid_hotkey(value):
    if not isinstance(value, str):
        return False
    *modifiers, key = value.split("+")
    return (bool(modifiers) and key in KEYS and len(set(modifiers)) == len(modifiers)
            and all(modifier in MODIFIERS for modifier in modifiers))


class Hotkeys:
    def __init__(self, window_handle, actions, on_message=None):
        self.window = window_handle
        self.on_message = on_message
        self.identifiers = {action: (2 * index + 1, 2 * index + 2)
                            for index, action in enumerate(actions)}
        self.registered = {}
        self.pending = []
        self.callback = wndproc(self.dispatch)
        self.previous = set_long(self.window, -4, c.cast(self.callback, c.c_void_p).value)
        if not self.previous:
            raise c.WinError(c.get_last_error())

    def dispatch(self, hwnd, message, wparam, lparam):
        if message == 0x0312:
            for action, (identifier, _) in self.registered.items():
                if wparam == identifier:
                    self.pending.append(action)
                    break
            return 0
        if self.on_message is not None and self.on_message(message, wparam, lparam):
            return 0
        return call_proc(self.previous, hwnd, message, wparam, lparam)

    def update(self, action, value, persist=None):
        if not valid_hotkey(value):
            return False
        identifier, active = self.registered.get(action, (None, None))
        if value == active:
            return True if persist is None or persist() else None
        *modifiers, key = value.split("+")
        mask = 0x4000 | sum(MODIFIERS[modifier] for modifier in modifiers)
        code = 0x6F + int(key[1:]) if len(key) > 1 else ord(key)
        primary, alternate = self.identifiers[action]
        candidate = alternate if identifier == primary else primary
        if not register(self.window, candidate, mask, code):
            return False
        if persist is not None and not persist():
            unregister(self.window, candidate)
            return None
        if identifier is not None:
            unregister(self.window, identifier)
        self.registered[action] = candidate, value
        self.pending = [pending for pending in self.pending if pending != action]
        return True

    def requested(self):
        pending, self.pending = self.pending, []
        return pending

    def close(self):
        for identifier, _ in self.registered.values():
            unregister(self.window, identifier)
        set_long(self.window, -4, self.previous)


def startup_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_NAME)
            return True
    except FileNotFoundError:
        return False


def set_startup(enabled):
    if enabled:
        command = [sys.executable]
        if not getattr(sys, "frozen", False):
            interpreter = Path(sys.executable).with_name("pythonw.exe")
            if interpreter.is_file():
                command = [str(interpreter)]
            command.append(str(Path(__file__).with_name("main.py").resolve()))
        command.append("--startup")
        value = subprocess.list2cmdline(command)
        if len(value.encode("utf-16-le")) // 2 > 260:
            raise OSError("程序路径过长，请将应用移到较短的路径后重试。")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, value)
    else:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, RUN_NAME)
        except FileNotFoundError:
            pass
