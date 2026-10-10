"""Full-screen picker and the temporary spot marker."""

from __future__ import annotations

import tkinter as tk
from typing import Callable

from .. import winapi
from .theme import FONT, Kit

MARKER_KEY = "#FF00FF"  # painted transparent


class Picker:
    """Dims every screen and waits for one click. Esc or right-click cancels.

    `done(point)` gets the clicked screen point, or None if cancelled.
    """

    def __init__(self, kit: Kit, prompt: str, done: Callable[[tuple[int, int] | None], None],
                 hide: list[tk.Misc]):
        self.kit, self.done, self.hide = kit, done, hide
        left, top, width, height = winapi.virtual_screen()
        for window in hide:
            window.withdraw()
        win = tk.Toplevel(kit.root)
        self.win = win
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", 0.35)
        win.configure(bg="black", cursor="crosshair")
        canvas = tk.Canvas(win, bg="black", highlightthickness=0, cursor="crosshair")
        canvas.pack(fill="both", expand=True)
        cx, cy = winapi.cursor_position()
        m_left, m_top, m_right, _ = winapi.monitor_bounds(cx, cy)
        canvas.create_text((m_left + m_right) // 2 - left, m_top - top + kit.px(60), fill="white",
                           font=(FONT, 18, "bold"), text=prompt)
        win.geometry(f"{width}x{height}+{left}+{top}")
        win.bind("<ButtonPress-1>", lambda _e: self.finish(True))
        win.bind("<ButtonPress-3>", lambda _e: self.finish(False))
        win.bind("<Escape>", lambda _e: self.finish(False))
        win.focus_force()

    def finish(self, accept: bool) -> None:
        if self.win is None:
            return
        point = None
        if accept:
            try:
                point = winapi.cursor_position()
            except OSError:
                point = None
        self.win.destroy()
        self.win = None
        # Let the overlay disappear before anything looks at what's under the point.
        self.kit.root.update()
        for window in self.hide:
            window.deiconify()
        self.done(point)


class Marker:
    """Crosshair shown over a screen point for a few seconds."""

    def __init__(self, kit: Kit, x: int, y: int, seconds: float = 3.0):
        size = kit.px(96)
        half = size // 2
        red = "#E5484D"
        win = tk.Toplevel(kit.root)
        self.win = win
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=MARKER_KEY)
        win.attributes("-transparentcolor", MARKER_KEY)
        win.geometry(f"{size}x{size}+{x - half}+{y - half}")
        canvas = tk.Canvas(win, width=size, height=size, bg=MARKER_KEY, highlightthickness=0, bd=0)
        canvas.pack()
        ring = kit.px(23)
        inner, outer = kit.px(15), kit.px(44)
        for color, width in (("white", kit.px(6)), (red, kit.px(3))):
            canvas.create_oval(half - ring, half - ring, half + ring, half + ring, outline=color,
                               width=width)
            canvas.create_line(half, half - outer, half, half - inner, fill=color, width=width)
            canvas.create_line(half, half + inner, half, half + outer, fill=color, width=width)
            canvas.create_line(half - outer, half, half - inner, half, fill=color, width=width)
            canvas.create_line(half + inner, half, half + outer, half, fill=color, width=width)
        win.after(round(seconds * 1000), self.close)

    def close(self) -> None:
        if self.win is not None and self.win.winfo_exists():
            self.win.destroy()
        self.win = None
