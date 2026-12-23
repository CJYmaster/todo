"""Windows notification-area icon and native context menu."""

import ctypes as c
from pathlib import Path
import time

import windows as win
from windows import w

TRAY_MESSAGE = 0x8001
ICON_ID = 1
NIM_ADD, NIM_DELETE, NIM_SETFOCUS, NIM_SETVERSION = 0, 2, 3, 4
ICON_PATH = Path(__file__).with_name("assets") / "todo.ico"


class NotifyIconData(c.Structure):
    _fields_ = [
        ("size", w.DWORD), ("window", w.HWND), ("id", w.UINT),
        ("flags", w.UINT), ("callback", w.UINT), ("icon", w.HICON),
        ("tip", w.WCHAR * 128), ("state", w.DWORD), ("state_mask", w.DWORD),
        ("info", w.WCHAR * 256), ("version", w.UINT),
        ("info_title", w.WCHAR * 64), ("info_flags", w.DWORD),
        ("guid", c.c_byte * 16), ("balloon_icon", w.HICON),
    ]


notify = win.bind(c.WinDLL("shell32", use_last_error=True), "Shell_NotifyIconW",
                  w.BOOL, w.DWORD, c.POINTER(NotifyIconData))
load_image = win.bind(win.user, "LoadImageW", w.HANDLE, w.HINSTANCE, w.LPCWSTR,
                      w.UINT, c.c_int, c.c_int, w.UINT)
destroy_icon = win.bind(win.user, "DestroyIcon", w.BOOL, w.HICON)
register_message = win.bind(win.user, "RegisterWindowMessageW", w.UINT, w.LPCWSTR)
create_menu = win.bind(win.user, "CreatePopupMenu", w.HMENU)
append_menu = win.bind(win.user, "AppendMenuW", w.BOOL, w.HMENU, w.UINT, c.c_size_t, w.LPCWSTR)
track_menu = win.bind(win.user, "TrackPopupMenu", w.UINT, w.HMENU, w.UINT,
                     c.c_int, c.c_int, c.c_int, w.HWND, c.c_void_p)
destroy_menu = win.bind(win.user, "DestroyMenu", w.BOOL, w.HMENU)
post_message = win.bind(win.user, "PostMessageW", w.BOOL, w.HWND, w.UINT, c.c_size_t, win.ptr)


class Tray:
    def __init__(self, window, title):
        self.window = window
        self.taskbar_created = register_message("TaskbarCreated")
        self.data = NotifyIconData()
        self.data.size = c.sizeof(self.data)
        self.data.window, self.data.id = window, ICON_ID
        self.data.flags = 0x87  # NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_SHOWTIP
        self.data.callback, self.data.tip = TRAY_MESSAGE, title
        self.data.icon = load_image(None, str(ICON_PATH), 1, 32, 32, 0x0010)
        if not self.data.icon:
            raise c.WinError(c.get_last_error())
        self.present = self.version4 = False
        self.pending = None
        self.retry_at = 0
        self.refresh()

    def refresh(self):
        if not self.present and time.monotonic() >= self.retry_at:
            self.retry_at = time.monotonic() + 2
            self.present = bool(notify(NIM_ADD, c.byref(self.data)))
            if self.present:
                self.data.version = 4
                self.version4 = bool(notify(NIM_SETVERSION, c.byref(self.data)))

    def on_message(self, message, wparam, lparam):
        if message == self.taskbar_created:
            notify(NIM_DELETE, c.byref(self.data))
            self.present = False
            self.retry_at = 0
            return True
        if message != TRAY_MESSAGE:
            return False
        event = lparam & 0xFFFF
        if event in (0x202, 0x400, 0x401):  # WM_LBUTTONUP, NIN_SELECT, NIN_KEYSELECT
            self.pending = ("open", None)
        elif event in (0x7B, 0x205):  # WM_CONTEXTMENU, WM_RBUTTONUP
            if self.version4 and event == 0x7B:
                point = (c.c_short(wparam & 0xFFFF).value, c.c_short((wparam >> 16) & 0xFFFF).value)
            else:
                pointer = win.mouse()
                point = pointer.x, pointer.y
            self.pending = ("menu", point)
        return True

    def requested(self):
        self.refresh()
        pending, self.pending = self.pending, None
        return pending

    def menu(self, point, ball_visible):
        menu = create_menu()
        if not menu:
            return 0
        try:
            append_menu(menu, 0, 1, "打开待办")
            append_menu(menu, 0, 2, "设置")
            append_menu(menu, 0, 4, "隐藏浮球" if ball_visible else "显示浮球")
            append_menu(menu, 0x800, 0, None)
            append_menu(menu, 0, 3, "退出")
            win.activate(self.window)
            return track_menu(menu, 0x182, *point, 0, self.window, None)
        finally:
            destroy_menu(menu)
            post_message(self.window, 0, 0, 0)
            notify(NIM_SETFOCUS, c.byref(self.data))

    def close(self):
        if self.present:
            notify(NIM_DELETE, c.byref(self.data))
        destroy_icon(self.data.icon)
