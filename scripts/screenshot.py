"""Save part of the Windows screen as a PNG, using only the standard library."""
import ctypes
from ctypes import wintypes
from pathlib import Path

from steadyclick.icon import encode_png

SRCCOPY, CAPTUREBLT = 0x00CC0020, 0x40000000
DIB_RGB_COLORS = 0


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


def bgrx_to_rgb(data: bytes) -> bytes:
    """Windows stores each pixel as blue, green, red and an unused byte."""
    rgb = bytearray(len(data) // 4 * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = data[2::4], data[1::4], data[0::4]
    return bytes(rgb)


def capture(left: int, top: int, width: int, height: int) -> bytes:
    """Read screen pixels as RGB bytes, top row first."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    handle, integer = ctypes.c_void_p, ctypes.c_int
    for function, result, arguments in (
            (user32.GetDC, handle, (handle,)),
            (user32.ReleaseDC, integer, (handle, handle)),
            (gdi32.CreateCompatibleDC, handle, (handle,)),
            (gdi32.CreateCompatibleBitmap, handle, (handle, integer, integer)),
            (gdi32.SelectObject, handle, (handle, handle)),
            (gdi32.BitBlt, wintypes.BOOL, (handle, integer, integer, integer, integer,
                                           handle, integer, integer, wintypes.DWORD)),
            (gdi32.GetDIBits, integer, (handle, handle, wintypes.UINT, wintypes.UINT,
                                        handle, handle, wintypes.UINT)),
            (gdi32.DeleteObject, wintypes.BOOL, (handle,)),
            (gdi32.DeleteDC, wintypes.BOOL, (handle,))):
        function.restype, function.argtypes = result, arguments

    def check(value):
        if not value:
            raise ctypes.WinError(ctypes.get_last_error())
        return value

    screen = check(user32.GetDC(None))
    memory = bitmap = None
    try:
        memory = check(gdi32.CreateCompatibleDC(screen))
        bitmap = check(gdi32.CreateCompatibleBitmap(screen, width, height))
        previous = check(gdi32.SelectObject(memory, bitmap))
        copied = gdi32.BitBlt(memory, 0, 0, width, height, screen, left, top, SRCCOPY | CAPTUREBLT)
        gdi32.SelectObject(memory, previous)  # GetDIBits needs the bitmap unselected
        check(copied)
        # A negative height asks for the top row first.
        header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32)
        data = ctypes.create_string_buffer(width * height * 4)
        if gdi32.GetDIBits(memory, bitmap, 0, height, data, ctypes.byref(header),
                           DIB_RGB_COLORS) != height:
            raise OSError("Couldn't read the screen pixels.")
        return bgrx_to_rgb(data.raw)
    finally:
        if bitmap:
            gdi32.DeleteObject(bitmap)
        if memory:
            gdi32.DeleteDC(memory)
        user32.ReleaseDC(None, screen)


def save_screenshot(path: Path, left: int, top: int, width: int, height: int) -> None:
    rgb = capture(left, top, width, height)
    if len(set(rgb)) < 10:
        raise RuntimeError("The screenshot is blank.")
    path.write_bytes(encode_png(width, height, rgb))
