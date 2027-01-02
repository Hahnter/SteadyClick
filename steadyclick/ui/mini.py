"""The mini view: a small always-on-top bar with the status, profile, Pause and Stop."""

from __future__ import annotations

import tkinter as tk

from .. import winapi


def free_corner(work, size, points, gap) -> tuple[int, int]:
    """The corner of a work area whose bar would cover the fewest click points.

    Corners are tried from the bottom right, which is usually the quietest.
    """
    left, top, right, bottom = work
    width, height = size
    corners = [(x, y) for y in (bottom - height - gap, top + gap)
               for x in (right - width - gap, left + gap)]
    return min(corners, key=lambda corner: covered(corner, size, points, gap))


def covered(corner, size, points, margin) -> int:
    x, y = corner
    return sum(x - margin <= px < x + size[0] + margin and y - margin <= py < y + size[1] + margin
               for px, py in points)


class MiniView:
    def __init__(self, host, points=()):
        self.host, self.leaving = host, False
        kit, c = host.kit, host.c
        # Not transient: it has to stay visible while the main window is hidden.
        win = self.win = tk.Toplevel(host.root, bg=c["border"])
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        body = tk.Frame(win, bg=c["card"])
        body.pack(padx=1, pady=1)
        text = kit.frame(body)
        text.pack(side="left", padx=kit.px((12, 10)), pady=kit.px(6))
        self.status = kit.label(text, "", bold=True, anchor="w", width=26)
        self.status.pack(fill="x")
        line = kit.frame(text)
        line.pack(fill="x")
        self.count = kit.muted(line)
        self.count.pack(side="left")
        self.profile_btn = kit.link(line, "", self._profiles, bg=c["card"])
        self.profile_btn.config(takefocus=False, padx=0, pady=0,
                                disabledforeground=c["muted"])
        self.profile_btn.pack(side="right")
        kit.tip(self.profile_btn, "Switch profile")
        self.start_btn = kit.small_button(body, "", host.toggle, bold=True)
        self.pause_btn = kit.small_button(body, "", host.engine.toggle_pause)
        self.open_btn = kit.small_button(body, "Open", host.leave_mini)
        for button, width in ((self.start_btn, 5), (self.pause_btn, 7), (self.open_btn, 5)):
            button.config(width=width, pady=kit.px(6), takefocus=False)
            button.pack(side="left", padx=kit.px((0, 6)))
        for widget in (body, text, line, self.status, self.count):
            widget.config(cursor="fleur")
            widget.bind("<ButtonPress-1>", self._grab)
            widget.bind("<B1-Motion>", self._drag)
        kit.tip(self.open_btn, "Return to the full window")
        self.refresh()
        win.update_idletasks()
        self.size = win.winfo_reqwidth(), win.winfo_reqheight()
        self.gap = kit.px(16)
        if host.mini_pos is None:
            self.place(points)
        else:
            self._move_to(*host.mini_pos)
            self.avoid(points)
        win.deiconify()
        win.update_idletasks()
        winapi.never_activate(win)

    def refresh(self):
        host, c = self.host, self.host.c
        text, color = host.status
        self.status.config(text=text if len(text) <= 29 else text[:28] + "…", fg=c[color])
        self.count.config(text=host.count_label.cget("text"))
        running = host.running
        name = host.store.active
        self.profile_btn.config(text=(name if len(name) <= 20 else name[:19] + "…") + " ▾",
                                state="disabled" if running else "normal")
        self.start_btn.config(text="Stop" if running else "Start",
                              bg=c["danger_button"] if running else c["button"],
                              activebackground=c["danger_active"] if running
                              else c["button_active"],
                              fg=c["on_button"], activeforeground=c["on_button"])
        self.pause_btn.config(text="Resume" if host.paused else "Pause",
                              state="normal" if running else "disabled")

    def _profiles(self):
        menu = self.host.kit.menu(self.win)
        self.host.fill_profile_menu(menu)
        menu.tk_popup(self.profile_btn.winfo_rootx(),
                      self.profile_btn.winfo_rooty() + self.profile_btn.winfo_height())

    def place(self, points):
        root = self.host.root
        work = winapi.work_area(root.winfo_rootx(), root.winfo_rooty())
        self._move_to(*free_corner(work, self.size, points, self.gap))

    def avoid(self, points):
        """Move only if the bar would sit on a spot that is about to be clicked."""
        if covered(self.host.mini_pos, self.size, points, self.gap):
            self.place(points)

    def _move_to(self, x, y):
        self.host.mini_pos = (x, y)
        self.win.geometry(f"+{x}+{y}")

    def _grab(self, event):
        self.offset = event.x_root - self.win.winfo_x(), event.y_root - self.win.winfo_y()

    def _drag(self, event):
        self._move_to(event.x_root - self.offset[0], event.y_root - self.offset[1])

    def contains(self, x, y) -> bool:
        left, top = self.win.winfo_x(), self.win.winfo_y()
        return left <= x < left + self.size[0] and top <= y < top + self.size[1]

    def close(self):
        self.win.destroy()
