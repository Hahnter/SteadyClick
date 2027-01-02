"""Full-screen picker and the temporary spot markers."""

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


def group_points(points) -> list[tuple[int, int, str]]:
    """Merge steps that share a spot: [(x, y, "1, 3"), ...] in first-use order."""
    groups: dict[tuple[int, int], list[int]] = {}
    for number, point in points:
        groups.setdefault(point, []).append(number)
    return [(x, y, ", ".join(map(str, numbers[:4])) + ("…" if len(numbers) > 4 else ""))
            for (x, y), numbers in groups.items()]


class StepMarkers:
    """Every step's spot, numbered and joined in order, shown for a few seconds."""

    def __init__(self, kit: Kit, points, seconds: float = 6.0):
        left, top, width, height = winapi.virtual_screen()
        win = self.win = tk.Toplevel(kit.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=MARKER_KEY)
        win.attributes("-transparentcolor", MARKER_KEY)
        win.geometry(f"{width}x{height}+{left}+{top}")
        canvas = self.canvas = tk.Canvas(win, bg=MARKER_KEY, highlightthickness=0, bd=0)
        canvas.pack(fill="both", expand=True)
        path = [(x - left, y - top) for _number, (x, y) in points]
        for (x1, y1), (x2, y2) in zip(path, path[1:]):
            if (x1, y1) != (x2, y2):
                for color, thick in (("white", kit.px(4)), ("#1769D2", kit.px(2))):
                    canvas.create_line(x1, y1, x2, y2, fill=color, width=thick, arrow="last")
        ring = kit.px(7)
        for x, y, text in group_points(points):
            x, y = x - left, y - top
            canvas.create_oval(x - ring, y - ring, x + ring, y + ring, outline="#E5484D",
                               width=kit.px(3))
            # Keep the badge on screen when the spot is near the right or top edge.
            side = -1 if x > width - kit.px(90) else 1
            label = canvas.create_text(x + side * kit.px(14), y + kit.px(16 if y < 40 else -14),
                                       text=text, fill="white", font=(FONT, 11, "bold"),
                                       anchor="w" if side > 0 else "e")
            x1, y1, x2, y2 = canvas.bbox(label)
            pad = kit.px(5)
            badge = canvas.create_rectangle(x1 - pad, y1 - 1, x2 + pad, y2 + 1, fill="#C03939",
                                            outline="white")
            canvas.tag_lower(badge, label)
        win.after(round(seconds * 1000), self.close)

    def close(self) -> None:
        if self.win is not None and self.win.winfo_exists():
            self.win.destroy()
        self.win = None


class RestRing:
    """A small ring beside the cursor that fills up until the next Rest click."""

    def __init__(self, kit: Kit):
        size = self.size = kit.px(26)
        self.gap = kit.px(16)
        win = self.win = tk.Toplevel(kit.root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=MARKER_KEY)
        win.attributes("-transparentcolor", MARKER_KEY)
        canvas = self.canvas = tk.Canvas(win, width=size, height=size, bg=MARKER_KEY,
                                         highlightthickness=0, bd=0)
        canvas.pack()
        edge, width = kit.px(5), kit.px(4)
        box = (edge, edge, size - edge, size - edge)
        canvas.create_oval(*box, outline="white", width=width + kit.px(2))
        canvas.create_oval(*box, outline="#9AA5B1", width=width)
        self.arc = canvas.create_arc(*box, start=90, extent=0, style="arc", outline="#1769D2",
                                     width=width)
        win.update_idletasks()
        winapi.click_through(win)

    def show(self, fraction: float | None, point: tuple[int, int]) -> None:
        if fraction is None:
            self.win.withdraw()
            return
        x, y = ring_corner(point, self.size, self.gap, winapi.monitor_bounds(*point))
        self.canvas.itemconfigure(self.arc, extent=-359.9 * min(1.0, fraction))
        self.win.geometry(f"+{x}+{y}")
        if not self.win.winfo_viewable():
            self.win.deiconify()

    def close(self) -> None:
        self.win.destroy()


def ring_corner(point, size, gap, screen) -> tuple[int, int]:
    """Below and right of the cursor, or the other side near a screen edge."""
    (x, y), (_left, _top, right, bottom) = point, screen
    return (x + gap if x + gap + size <= right else x - gap - size,
            y + gap if y + gap + size <= bottom else y - gap - size)
