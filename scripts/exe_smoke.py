"""Launch the packaged EXE, find its actual window, then close it cleanly."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def main():
    exe = Path(sys.argv[1]).resolve()
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (callback_type, wintypes.LPARAM)
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    # PyInstaller one-file apps spawn a child process; the window title identifies it.
    with tempfile.TemporaryDirectory() as folder:
        import os
        env = dict(os.environ, APPDATA=folder)
        process = subprocess.Popen([str(exe)], env=env)
        try:
            deadline = time.monotonic() + 30
            found = []
            while time.monotonic() < deadline and process.poll() is None:
                def visit(hwnd, _):
                    title = ctypes.create_unicode_buffer(256)
                    user32.GetWindowTextW(hwnd, title, len(title))
                    if title.value == "SteadyClick" and user32.IsWindowVisible(hwnd):
                        found.append(hwnd)
                    return True
                user32.EnumWindows(callback_type(visit), 0)
                if found:
                    break
                time.sleep(0.1)
            if not found:
                raise RuntimeError(f"Packaged window did not open; exit={process.poll()}")
            user32.PostMessageW(found[0], 0x0010, 0, 0)  # WM_CLOSE
            if process.wait(timeout=15) != 0:
                raise RuntimeError("Packaged app failed while closing")
            print("Packaged EXE opened its window and closed cleanly.")
        finally:
            if process.poll() is None:
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], check=False)


if __name__ == "__main__":
    main()
