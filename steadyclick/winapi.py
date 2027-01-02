"""Thin wrappers around the Windows calls SteadyClick needs.

Mouse input goes through SendInput. Every injected event carries
INJECTED_TAG in dwExtraInfo so SteadyClick can tell its own clicks apart
from the user's when it watches the mouse.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import sys

IS_WINDOWS = sys.platform == "win32"
LOAD_LIBRARY_SEARCH_SYSTEM32 = 0x800


def _system_dll(name: str):
    """Load a DLL from System32 only, so one planted beside the EXE is never used."""
    return ctypes.WinDLL(name, use_last_error=True, winmode=LOAD_LIBRARY_SEARCH_SYSTEM32)


user32 = _system_dll("user32.dll") if IS_WINDOWS else None
kernel32 = _system_dll("kernel32.dll") if IS_WINDOWS else None
winmm = _system_dll("winmm.dll") if IS_WINDOWS else None

INJECTED_TAG = 0x53434C4B  # "SCLK"

INPUT_MOUSE = 0
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010
MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP = 0x0020, 0x0040
MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP = 0x0080, 0x0100
MOUSEEVENTF_WHEEL, WHEEL_DELTA = 0x0800, 120
XBUTTON1, XBUTTON2 = 0x0001, 0x0002

# button name -> (down flag, up flag, mouseData)
BUTTONS = {
    "Left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP, 0),
    "Right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP, 0),
    "Middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP, 0),
    "Back": (MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP, XBUTTON1),
    "Forward": (MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP, XBUTTON2),
}

SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 78, 79


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT), ("rcWork", RECT),
                ("dwFlags", wintypes.DWORD)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


if IS_WINDOWS:
    user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
    user32.SendInput.restype = wintypes.UINT
    user32.GetCursorPos.argtypes = (ctypes.POINTER(POINT),)
    user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
    user32.GetSystemMetrics.argtypes = (ctypes.c_int,)
    user32.MonitorFromPoint.argtypes = (POINT, wintypes.DWORD)
    user32.MonitorFromPoint.restype = wintypes.HMONITOR
    user32.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(MONITORINFO))
    user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
    user32.GetAsyncKeyState.restype = ctypes.c_short
    kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    kernel32.CreateMutexW.restype = wintypes.HANDLE


def cursor_position() -> tuple[int, int]:
    point = POINT()
    if not user32.GetCursorPos(ctypes.byref(point)):
        raise OSError("Couldn't read the mouse position.")
    return point.x, point.y


def move_cursor(x: int, y: int) -> None:
    if not user32.SetCursorPos(x, y):
        raise OSError("Couldn't move the mouse.")


def virtual_screen() -> tuple[int, int, int, int]:
    """Bounds of all monitors together as (left, top, width, height)."""
    return (user32.GetSystemMetrics(SM_XVIRTUALSCREEN), user32.GetSystemMetrics(SM_YVIRTUALSCREEN),
            user32.GetSystemMetrics(SM_CXVIRTUALSCREEN), user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))


def monitor_bounds(x: int, y: int) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) of the monitor nearest a point; right/bottom exclusive."""
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    monitor = user32.MonitorFromPoint(POINT(x, y), 2)  # MONITOR_DEFAULTTONEAREST
    if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        left, top, width, height = virtual_screen()
        return left, top, left + width, top + height
    r = info.rcMonitor
    return r.left, r.top, r.right, r.bottom


def _send_mouse(flags: int, data: int) -> None:
    event = INPUT(type=INPUT_MOUSE)
    event.u.mi = MOUSEINPUT(0, 0, data, flags, 0, INJECTED_TAG)
    if user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(INPUT)) != 1:
        raise OSError("Windows blocked the click. The program may be running as administrator.")


def press(button: str) -> None:
    down, _up, data = BUTTONS[button]
    _send_mouse(down, data)


def release(button: str) -> None:
    _down, up, data = BUTTONS[button]
    _send_mouse(up, data)


def scroll(notches: int) -> None:
    """Turn the wheel. Positive notches scroll up."""
    _send_mouse(MOUSEEVENTF_WHEEL, (notches * WHEEL_DELTA) & 0xFFFFFFFF)


LOOK_SIZE = 15


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


if IS_WINDOWS:
    gdi32 = _system_dll("gdi32.dll")
    user32.GetDC.argtypes = (wintypes.HWND,)
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = (wintypes.HWND, wintypes.HDC)
    gdi32.CreateCompatibleDC.argtypes = (wintypes.HDC,)
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = (wintypes.HDC, ctypes.c_int, ctypes.c_int)
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = (wintypes.HDC, wintypes.HGDIOBJ)
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.BitBlt.argtypes = (wintypes.HDC, *(ctypes.c_int,) * 4, wintypes.HDC,
                             ctypes.c_int, ctypes.c_int, wintypes.DWORD)
    gdi32.GetDIBits.argtypes = (wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
                                ctypes.c_void_p, ctypes.POINTER(BITMAPINFOHEADER), wintypes.UINT)
    gdi32.DeleteObject.argtypes = (wintypes.HGDIOBJ,)
    gdi32.DeleteDC.argtypes = (wintypes.HDC,)


def look(x: int, y: int) -> bytes:
    """The colors of a small square around a screen point, four bytes per pixel.

    The cursor itself isn't included. The pixels stay in memory and are never saved.
    """
    size = LOOK_SIZE
    pixels = ctypes.create_string_buffer(size * size * 4)
    header = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=size,
                              biHeight=-size, biPlanes=1, biBitCount=32)
    screen = user32.GetDC(None)
    memory = gdi32.CreateCompatibleDC(screen)
    bitmap = gdi32.CreateCompatibleBitmap(screen, size, size)
    try:
        old = gdi32.SelectObject(memory, bitmap)
        copied = gdi32.BitBlt(memory, 0, 0, size, size, screen, x - size // 2, y - size // 2,
                              0x00CC0020)  # SRCCOPY
        gdi32.SelectObject(memory, old)
        if not copied or gdi32.GetDIBits(screen, bitmap, 0, size, pixels, ctypes.byref(header),
                                         0) != size:
            raise OSError("Couldn't check how the spot looks.")
        return pixels.raw
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(None, screen)


class WindowsMouse:
    """The real mouse. The engine takes any object with these methods."""

    press = staticmethod(press)
    release = staticmethod(release)
    scroll = staticmethod(scroll)
    look = staticmethod(look)
    position = staticmethod(cursor_position)
    move = staticmethod(move_cursor)
    screen = staticmethod(virtual_screen)
    monitor = staticmethod(monitor_bounds)

    @staticmethod
    def over_app(x: int, y: int) -> bool:
        return over_app(x, y)


def high_resolution_timer(enable: bool) -> None:
    """Ask Windows for 1 ms timer resolution while a run is active."""
    if winmm is None:
        return
    (winmm.timeBeginPeriod if enable else winmm.timeEndPeriod)(1)


def play_alert(ok: bool) -> None:
    """Play the Windows information or warning sound without waiting for it."""
    if user32 is not None:
        user32.MessageBeep(0x40 if ok else 0x30)


def claim_single_instance(name: str):
    """Return a mutex handle, or None when another copy already holds it."""
    handle = kernel32.CreateMutexW(None, False, f"Local\\{name}.SingleInstance")
    if handle and ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        return None
    return handle


# DPI ---------------------------------------------------------------------

def enable_dpi_awareness() -> None:
    """Use real pixels everywhere, so picked spots and clicks are exact on scaled displays.

    Must run before the first window is created.
    """
    if user32 is None:
        return
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = (ctypes.c_void_p,)
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):  # per-monitor v2
            return
    except AttributeError:
        pass
    try:
        _system_dll("shcore.dll").SetProcessDpiAwareness(2)  # Windows 8.1 fallback
    except (AttributeError, OSError):
        pass


def system_scale() -> float:
    """Display scale of the primary monitor: 1.0 at 100%, 1.25 at 125%."""
    try:
        return user32.GetDpiForSystem() / 96.0
    except AttributeError:
        return 1.0


def work_area(x: int, y: int) -> tuple[int, int, int, int]:
    """Usable monitor bounds, excluding the taskbar."""
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    monitor = user32.MonitorFromPoint(POINT(x, y), 2)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        raise OSError("Couldn't read the screen size.")
    r = info.rcWork
    return r.left, r.top, r.right, r.bottom


# Windows (the GUI kind) -------------------------------------------------

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
GA_ROOT = 2

if IS_WINDOWS:
    _HWND = wintypes.HWND
    user32.WindowFromPoint.argtypes = (POINT,)
    user32.WindowFromPoint.restype = _HWND
    user32.GetAncestor.argtypes = (_HWND, wintypes.UINT)
    user32.GetAncestor.restype = _HWND
    user32.GetForegroundWindow.restype = _HWND
    user32.IsWindow.argtypes = (_HWND,)
    user32.IsWindowVisible.argtypes = (_HWND,)
    user32.IsIconic.argtypes = (_HWND,)
    user32.GetWindowTextW.argtypes = (_HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetClassNameW.argtypes = (_HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetWindowThreadProcessId.argtypes = (_HWND, ctypes.POINTER(wintypes.DWORD))
    user32.ClientToScreen.argtypes = (_HWND, ctypes.POINTER(POINT))
    user32.ScreenToClient.argtypes = (_HWND, ctypes.POINTER(POINT))
    user32.GetClientRect.argtypes = (_HWND, ctypes.POINTER(RECT))
    _ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, _HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (_ENUM_PROC, wintypes.LPARAM)
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


def window_title(hwnd) -> str:
    buffer = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buffer, 512)
    return buffer.value


def window_class(hwnd) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def window_exe(hwnd) -> str:
    """File name of the program that owns a window, e.g. "notepad.exe", or ""."""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not process:
        return ""
    try:
        buffer = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if not kernel32.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(size)):
            return ""
        return buffer.value.rsplit("\\", 1)[-1].lower()
    finally:
        kernel32.CloseHandle(process)


def window_at(x: int, y: int):
    """Top-level window under a screen point, or None."""
    hwnd = user32.WindowFromPoint(POINT(x, y))
    return user32.GetAncestor(hwnd, GA_ROOT) if hwnd else None


def over_app(x: int, y: int) -> bool:
    """Whether a screen point is on one of this program's own windows."""
    hwnd = window_at(x, y)
    if not hwnd:
        return False
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value == os.getpid()


def describe_window(hwnd) -> dict:
    return {"exe": window_exe(hwnd), "cls": window_class(hwnd), "title": window_title(hwnd)}


def screen_to_client(hwnd, x: int, y: int) -> tuple[int, int]:
    point = POINT(x, y)
    if not user32.ScreenToClient(hwnd, ctypes.byref(point)):
        raise OSError("Couldn't read the window's position.")
    return point.x, point.y


class WindowFinder:
    """Finds a target window again by program, window class and title.

    Window handles change every time a program restarts, so the target is
    stored by description and looked up again when the cached handle dies.
    """

    def __init__(self):
        self._cache = None

    def find(self, exe: str, cls: str, title: str):
        hwnd = self._cache
        if hwnd and user32.IsWindow(hwnd) and self._matches(hwnd, exe, cls):
            return hwnd
        found = []

        def collect(candidate, _param):
            if user32.IsWindowVisible(candidate) and self._matches(candidate, exe, cls):
                found.append(candidate)
            return True

        user32.EnumWindows(_ENUM_PROC(collect), 0)
        exact = [h for h in found if window_title(h) == title]
        self._cache = (exact or found or [None])[0]
        return self._cache

    @staticmethod
    def _matches(hwnd, exe: str, cls: str) -> bool:
        return window_class(hwnd) == cls and window_exe(hwnd) == exe

    @staticmethod
    def in_front(hwnd) -> bool:
        return bool(hwnd) and user32.GetForegroundWindow() == hwnd and not user32.IsIconic(hwnd)

    @staticmethod
    def contains(hwnd, x: int, y: int) -> bool:
        """Require a client-area point belonging to this window, not an overlay."""
        local_x, local_y = screen_to_client(hwnd, x, y)
        rect = RECT()
        if not user32.GetClientRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
            raise OSError("Couldn't read the target window's size.")
        return (rect.left <= local_x < rect.right and rect.top <= local_y < rect.bottom
                and window_at(x, y) == hwnd)

    @staticmethod
    def to_screen(hwnd, x: int, y: int) -> tuple[int, int]:
        point = POINT(x, y)
        if not user32.ClientToScreen(hwnd, ctypes.byref(point)):
            raise OSError("Couldn't read the window's position.")
        return point.x, point.y


# Appearance --------------------------------------------------------------

def system_uses_dark_theme() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except (OSError, ImportError):
        return False


def set_dark_title_bar(hwnd, dark: bool) -> None:
    """Match the title bar to the theme (Windows 10 20H1 and later)."""
    try:
        value = ctypes.c_int(1 if dark else 0)
        _system_dll("dwmapi.dll").DwmSetWindowAttribute(
            wintypes.HWND(hwnd), 20, ctypes.byref(value), ctypes.sizeof(value))
    except (AttributeError, OSError):
        pass


def _add_ex_style(win, style: int) -> None:
    if not IS_WINDOWS:
        return
    gwl_exstyle = -20
    hwnd = wintypes.HWND(user32.GetParent(win.winfo_id()))
    get, put = user32.GetWindowLongPtrW, user32.SetWindowLongPtrW
    get.argtypes, get.restype = (wintypes.HWND, ctypes.c_int), ctypes.c_ssize_t
    put.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t)
    put.restype = ctypes.c_ssize_t
    put(hwnd, gwl_exstyle, get(hwnd, gwl_exstyle) | style)


WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW = 0x00000020, 0x00000080
WS_EX_LAYERED, WS_EX_NOACTIVATE = 0x00080000, 0x08000000


def never_activate(win) -> None:
    """Let a Tk window be clicked without taking focus from the program in front."""
    _add_ex_style(win, WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)


def click_through(win) -> None:
    """Make a Tk window ignore the mouse, so clicks reach whatever is under it."""
    _add_ex_style(win, WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED | WS_EX_TRANSPARENT)


def window_rect(hwnd) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) of a whole window, title bar included."""
    rect = RECT()
    user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom
