"""Windows desktop auto clicker."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import queue
import random
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from pynput import keyboard


APP = "AutoClicker"
CONFIG = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP / "settings.json"
BG, CARD, INK, MUTED = "#F4F6F8", "#FFFFFF", "#17212B", "#657383"
BORDER, BLUE, PALE, RED = "#DCE3E9", "#1769D2", "#EAF2FD", "#C03939"
user32 = ctypes.windll.user32 if sys.platform == "win32" else None
HWND_TOPMOST = wintypes.HWND(-1)
if user32 is not None:
    # Handles are pointer-sized; without these types -1 is passed as a 32-bit int and rejected.
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.SetWindowPos.restype = wintypes.BOOL


class Point(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


@dataclass(frozen=True)
class Settings:
    interval_ms: int = 100
    button: str = "Left"
    clicks_per_action: int = 1
    randomize: bool = False
    variance_ms: int = 20
    start_delay_s: int = 0
    repeat_count: int = 0
    position: str = "Cursor"
    x: int = 0
    y: int = 0
    hotkey: str = "f6"
    always_on_top: bool = False


def validate(s: Settings) -> None:
    ranges = (("interval_ms", 1, 3_600_000), ("variance_ms", 0, 3_600_000),
              ("start_delay_s", 0, 3600), ("repeat_count", 0, 10_000_000))
    for name, low, high in ranges:
        value = getattr(s, name)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{name.replace('_', ' ').capitalize()} must be between {low:,} and {high:,}.")
    if s.button not in ("Left", "Right", "Middle") or s.clicks_per_action not in (1, 2):
        raise ValueError("Choose a valid button and click action.")
    if s.position not in ("Cursor", "Fixed") or type(s.x) is not int or type(s.y) is not int:
        raise ValueError("Choose a valid position and whole-number coordinates.")
    if not isinstance(s.hotkey, str) or not s.hotkey or s.hotkey == "esc":
        raise ValueError("Choose a hotkey other than Esc.")
    if type(s.randomize) is not bool or type(s.always_on_top) is not bool:
        raise ValueError("Invalid option value.")


def load_settings() -> Settings:
    try:
        raw = json.loads(CONFIG.read_text(encoding="utf-8"))
        values = {name: raw.get(name, default) for name, default in asdict(Settings()).items()}
        settings = Settings(**values)
        validate(settings)
        return settings
    except (OSError, ValueError, TypeError, AttributeError):
        return Settings()


def save_settings(s: Settings) -> None:
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    temp = CONFIG.with_suffix(".tmp")
    temp.write_text(json.dumps(asdict(s), indent=2) + "\n", encoding="utf-8")
    temp.replace(CONFIG)


def current_position() -> tuple[int, int]:
    point = Point()
    if not user32.GetCursorPos(ctypes.byref(point)):
        raise OSError("Could not read cursor position.")
    return point.x, point.y


def click(button: str, fixed: tuple[int, int] | None) -> None:
    if fixed is not None and not user32.SetCursorPos(*fixed):
        raise OSError("Could not move the cursor.")
    down, up = {"Left": (0x0002, 0x0004), "Right": (0x0008, 0x0010),
                "Middle": (0x0020, 0x0040)}[button]
    user32.mouse_event(down, 0, 0, 0, 0)
    user32.mouse_event(up, 0, 0, 0, 0)


def interval_seconds(s: Settings) -> float:
    variance = random.uniform(-s.variance_ms, s.variance_ms) if s.randomize else 0
    return max(0.001, (s.interval_ms + variance) / 1000)


def key_name(key) -> str | None:
    if isinstance(key, keyboard.KeyCode):
        return key.char.lower() if key.char and len(key.char) == 1 else None
    return key.name.lower() if key.name else None


class AutoClicker:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.saved = load_settings()
        self.events: queue.SimpleQueue[tuple[int, str, object]] = queue.SimpleQueue()
        self.stop_event: threading.Event | None = None
        self.running = False
        self.run_id = 0
        self.count = 0
        self.hotkey = self.saved.hotkey
        self.capture_hotkey = False
        self.pressed: set[str] = set()
        self.spot_marker: tk.Toplevel | None = None
        self.picker: tk.Toplevel | None = None
        root.title(APP)
        root.geometry("520x700")
        root.minsize(500, 680)
        root.configure(bg=BG)
        root.attributes("-topmost", self.saved.always_on_top)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._build_ui()
        self._apply_settings(self.saved)
        self.listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
        self.listener.start()
        root.after(50, self._drain)

    def label(self, parent, text, size=10, color=INK, bold=False, bg=CARD):
        return tk.Label(parent, text=text, bg=bg, fg=color,
                        font=("Segoe UI", size, "bold" if bold else "normal"))

    def card(self, parent, title, subtitle=""):
        outer = tk.Frame(parent, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        outer.pack(fill="x", pady=(0, 6))
        inner = tk.Frame(outer, bg=CARD)
        inner.pack(fill="x", padx=16, pady=8)
        self.label(inner, title, 11, bold=True).pack(anchor="w")
        if subtitle:
            self.label(inner, subtitle, 9, MUTED).pack(anchor="w", pady=(1, 9))
        return inner

    def entry(self, parent, variable, width):
        widget = tk.Entry(parent, textvariable=variable, width=width, justify="center",
                          font=("Segoe UI", 10), bg="#F8FAFC", fg=INK, relief="flat",
                          highlightthickness=1, highlightbackground=BORDER, highlightcolor=BLUE)
        widget.bind("<FocusOut>", lambda _event: self._save_if_valid())
        return widget

    def _build_ui(self):
        shell = tk.Frame(self.root, bg=BG)
        shell.pack(fill="both", expand=True, padx=22, pady=12)
        top = tk.Frame(shell, bg=BG)
        top.pack(fill="x")
        self.label(top, APP, 19, bold=True, bg=BG).pack(side="left")
        self.hotkey_btn = tk.Button(top, command=self._capture, bg=PALE, fg=BLUE,
                                    relief="flat", cursor="hand2", padx=10, pady=5,
                                    font=("Segoe UI", 9, "bold"))
        self.hotkey_btn.pack(side="right")
        hero = tk.Frame(shell, bg="#E8F0FB", highlightbackground="#D6E4F6", highlightthickness=1)
        hero.pack(fill="x", pady=(10, 10))
        hero_inner = tk.Frame(hero, bg="#E8F0FB")
        hero_inner.pack(fill="x", padx=16, pady=10)
        self.status_label = self.label(hero_inner, "●  Ready", color=BLUE, bold=True, bg="#E8F0FB")
        self.status_label.pack(side="left")
        self.count_label = self.label(hero_inner, "0 clicks", bold=True, bg="#E8F0FB")
        self.count_label.pack(side="right")

        timing = self.card(shell, "Speed", "How often to click")
        row = tk.Frame(timing, bg=CARD)
        row.pack(fill="x")
        self.interval_var = tk.StringVar()
        self.entry(row, self.interval_var, 9).pack(side="left")
        self.label(row, "ms", color=MUTED).pack(side="left", padx=(6, 18))
        self.speed_label = self.label(row, "", color=BLUE, bold=True)
        self.speed_label.pack(side="left")
        self.interval_var.trace_add("write", lambda *_: self._update_speed())
        row = tk.Frame(timing, bg=CARD)
        row.pack(fill="x", pady=(10, 0))
        self.random_var = tk.BooleanVar()
        tk.Checkbutton(row, text="Randomize by up to ±", variable=self.random_var,
                       command=self._save_if_valid, bg=CARD, activebackground=CARD,
                       fg=INK, font=("Segoe UI", 9), bd=0).pack(side="left")
        self.variance_var = tk.StringVar()
        self.entry(row, self.variance_var, 6).pack(side="left", padx=(2, 5))
        self.label(row, "ms", 9, MUTED).pack(side="left")

        action = self.card(shell, "Click")
        row = tk.Frame(action, bg=CARD)
        row.pack(fill="x", pady=(8, 0))
        self.button_var = tk.StringVar()
        self.clicks_var = tk.IntVar()
        self.label(row, "Button", 9, MUTED).pack(side="left", padx=(0, 7))
        box = ttk.Combobox(row, textvariable=self.button_var, values=("Left", "Right", "Middle"),
                           state="readonly", width=9)
        box.pack(side="left")
        box.bind("<<ComboboxSelected>>", lambda _event: self._save_if_valid())
        self.label(row, "Type", 9, MUTED).pack(side="left", padx=(20, 7))
        for title, value in (("Single", 1), ("Double", 2)):
            tk.Radiobutton(row, text=title, variable=self.clicks_var, value=value,
                           command=self._save_if_valid, bg=CARD, activebackground=CARD,
                           font=("Segoe UI", 9), bd=0).pack(side="left")

        limits = self.card(shell, "Start and stop", "Stop after 0 = keep going")
        row = tk.Frame(limits, bg=CARD)
        row.pack(fill="x")
        self.delay_var, self.repeat_var = tk.StringVar(), tk.StringVar()
        self.label(row, "Start in", 9, MUTED).pack(side="left")
        self.entry(row, self.delay_var, 5).pack(side="left", padx=(7, 4))
        self.label(row, "sec", 9, MUTED).pack(side="left")
        self.label(row, "Stop after", 9, MUTED).pack(side="left", padx=(20, 7))
        self.entry(row, self.repeat_var, 8).pack(side="left")
        self.label(row, "times", 9, MUTED).pack(side="left", padx=(5, 0))

        position = self.card(shell, "Where to click")
        row = tk.Frame(position, bg=CARD)
        row.pack(fill="x", pady=(7, 6))
        self.position_var = tk.StringVar()
        for title, value in (("Follow mouse", "Cursor"), ("Fixed spot", "Fixed")):
            tk.Radiobutton(row, text=title, variable=self.position_var, value=value,
                           command=self._position_changed, bg=CARD, activebackground=CARD,
                           font=("Segoe UI", 9), bd=0).pack(side="left", padx=(0, 10))
        row = tk.Frame(position, bg=CARD)
        row.pack(fill="x")
        self.x_var, self.y_var = tk.StringVar(), tk.StringVar()
        self.label(row, "X", 9, MUTED).pack(side="left", padx=(0, 4))
        self.x_entry = self.entry(row, self.x_var, 6)
        self.x_entry.pack(side="left")
        self.label(row, "Y", 9, MUTED).pack(side="left", padx=(8, 4))
        self.y_entry = self.entry(row, self.y_var, 6)
        self.y_entry.pack(side="left")
        self.capture_btn = tk.Button(row, text="Pick spot", command=self._use_cursor,
                                     bg=PALE, fg=BLUE, relief="flat", cursor="hand2",
                                     font=("Segoe UI", 9), padx=7, pady=2)
        self.capture_btn.pack(side="left", padx=(15, 5))
        self.show_btn = tk.Button(row, text="Show spot", command=self._show_spot,
                                  bg=PALE, fg=BLUE, relief="flat", cursor="hand2",
                                  font=("Segoe UI", 9), padx=7, pady=2)
        self.show_btn.pack(side="left")

        row = tk.Frame(shell, bg=BG)
        row.pack(fill="x", pady=(1, 7))
        self.topmost_var = tk.BooleanVar()
        tk.Checkbutton(row, text="Always on top", variable=self.topmost_var,
                       command=self._topmost_changed, bg=BG, activebackground=BG,
                       fg=MUTED, font=("Segoe UI", 9), bd=0).pack(side="left")
        self.label(row, "Esc = stop", 9, MUTED, bg=BG).pack(side="right")
        self.start_btn = tk.Button(shell, command=self.toggle, bg=BLUE, fg="white",
                                   activebackground="#0E55B3", activeforeground="white",
                                   relief="flat", cursor="hand2", font=("Segoe UI", 11, "bold"), pady=10)
        self.start_btn.pack(fill="x")

    def _apply_settings(self, s):
        for var, value in ((self.interval_var, s.interval_ms), (self.button_var, s.button),
                           (self.clicks_var, s.clicks_per_action), (self.random_var, s.randomize),
                           (self.variance_var, s.variance_ms), (self.delay_var, s.start_delay_s),
                           (self.repeat_var, s.repeat_count), (self.position_var, s.position),
                           (self.x_var, s.x), (self.y_var, s.y), (self.topmost_var, s.always_on_top)):
            var.set(value)
        self._position_changed(save=False)
        self._set_hotkey_label()

    def _settings(self):
        try:
            s = Settings(int(self.interval_var.get()), self.button_var.get(), self.clicks_var.get(),
                         self.random_var.get(), int(self.variance_var.get()),
                         int(self.delay_var.get()), int(self.repeat_var.get()),
                         self.position_var.get(), int(self.x_var.get()), int(self.y_var.get()),
                         self.hotkey, self.topmost_var.get())
        except ValueError as exc:
            raise ValueError("Enter whole numbers in the boxes.") from exc
        validate(s)
        return s

    def _save_if_valid(self):
        try:
            save_settings(self._settings())
        except (ValueError, OSError):
            pass  # Start presents errors after editing is finished.

    def _update_speed(self):
        try:
            ms = int(self.interval_var.get())
            value = f"About {1000 / ms:.1f} times/sec" if ms > 0 else "Check the number"
        except ValueError:
            value = "Check the number"
        self.speed_label.config(text=value)

    def _position_changed(self, save=True):
        state = "normal" if self.position_var.get() == "Fixed" else "disabled"
        for widget in (self.x_entry, self.y_entry, self.capture_btn, self.show_btn):
            widget.config(state=state)
        if save:
            self._save_if_valid()

    def _use_cursor(self):
        if self.picker is not None:
            return
        left, top = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
        width, height = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
        self.root.withdraw()
        picker = tk.Toplevel(self.root)
        self.picker = picker
        picker.overrideredirect(True)
        picker.attributes("-topmost", True)
        picker.attributes("-alpha", 0.35)
        picker.configure(bg="black", cursor="crosshair")
        canvas = tk.Canvas(picker, bg="black", highlightthickness=0, cursor="crosshair")
        canvas.pack(fill="both", expand=True)
        canvas.create_text(left + width // 2, top + 60, fill="white", font=("Segoe UI", 18, "bold"),
                           text="Click the spot you want  •  Esc cancels")
        picker.update_idletasks()
        user32.SetWindowPos(picker.winfo_id(), HWND_TOPMOST, left, top, width, height, 0)
        picker.bind("<ButtonPress-1>", lambda _event: self._finish_pick(True))
        picker.bind("<ButtonPress-3>", lambda _event: self._finish_pick(False))
        picker.bind("<Escape>", lambda _event: self._finish_pick(False))
        picker.focus_force()

    def _cancel_pick(self):
        if self.picker is not None:
            self._finish_pick(False)

    def _finish_pick(self, accept):
        picker, self.picker = self.picker, None
        if picker is None:
            return
        try:
            point = current_position() if accept else None
        except OSError as exc:
            point = None
            messagebox.showerror(APP, str(exc))
        picker.destroy()
        self.root.deiconify()
        if point is None:
            return
        self.x_var.set(str(point[0]))
        self.y_var.set(str(point[1]))
        self._save_if_valid()
        self._show_spot()

    def _show_spot(self):
        try:
            x, y = int(self.x_var.get()), int(self.y_var.get())
        except ValueError:
            messagebox.showerror("Check the spot", "Enter whole numbers for X and Y.")
            return
        left = user32.GetSystemMetrics(76)
        top = user32.GetSystemMetrics(77)
        width = user32.GetSystemMetrics(78)
        height = user32.GetSystemMetrics(79)
        if not (left <= x < left + width and top <= y < top + height):
            messagebox.showerror("Check the spot", "This spot is outside your screens.")
            return
        if self.spot_marker is not None:
            self.spot_marker.destroy()
        marker = tk.Toplevel(self.root)
        self.spot_marker = marker
        marker.overrideredirect(True)
        marker.attributes("-topmost", True)
        marker.configure(bg="#FF00FF")
        marker.attributes("-transparentcolor", "#FF00FF")
        marker.geometry("96x96+0+0")
        canvas = tk.Canvas(marker, width=96, height=96, bg="#FF00FF",
                           highlightthickness=0, bd=0)
        canvas.pack()
        canvas.create_oval(25, 25, 71, 71, outline="white", width=6)
        canvas.create_oval(25, 25, 71, 71, outline=RED, width=3)
        for color, line_width in (("white", 6), (RED, 3)):
            canvas.create_line(48, 4, 48, 33, fill=color, width=line_width)
            canvas.create_line(48, 63, 48, 92, fill=color, width=line_width)
            canvas.create_line(4, 48, 33, 48, fill=color, width=line_width)
            canvas.create_line(63, 48, 92, 48, fill=color, width=line_width)
        marker.update_idletasks()
        if not user32.SetWindowPos(marker.winfo_id(), HWND_TOPMOST, x - 48, y - 48, 96, 96, 0x0010):
            marker.destroy()
            self.spot_marker = None
            messagebox.showerror("Show spot", "Could not show the spot.")
            return
        marker.after(3000, lambda: self._hide_spot(marker))

    def _hide_spot(self, marker):
        if self.spot_marker is marker:
            self.spot_marker = None
        if marker.winfo_exists():
            marker.destroy()

    def _topmost_changed(self):
        self.root.attributes("-topmost", self.topmost_var.get())
        self._save_if_valid()

    def _set_hotkey_label(self):
        self.hotkey_btn.config(text=f"Hotkey: {self.hotkey.upper()}", fg=BLUE)
        if not self.running:
            self.start_btn.config(text=f"Start ({self.hotkey.upper()})")

    def _capture(self):
        self.capture_hotkey = True
        self.hotkey_btn.config(text="Press a key (Esc cancels)", fg=RED)

    def _on_press(self, key):
        name = key_name(key)
        if not name or name in self.pressed:
            return
        self.pressed.add(name)
        if self.capture_hotkey:
            self.capture_hotkey = False
            self.events.put((self.run_id, "hotkey", name))
            if name == "esc" and self.running:
                self.events.put((self.run_id, "stop", None))
        elif name == "esc":
            self.events.put((self.run_id, "stop", None))
        elif name == self.hotkey:
            self.events.put((self.run_id, "toggle", None))

    def _on_release(self, key):
        name = key_name(key)
        if name:
            self.pressed.discard(name)

    def _drain(self):
        try:
            while True:
                run_id, event, data = self.events.get_nowait()
                if event == "hotkey":
                    self.capture_hotkey = False
                    if data != "esc":
                        self.hotkey = str(data)
                        self._save_if_valid()
                    self._set_hotkey_label()
                elif run_id != self.run_id:
                    continue
                elif event == "toggle" and not self.capture_hotkey:
                    self.toggle()
                elif event == "stop":
                    self._cancel_pick()
                    self.stop()
                elif event == "count" and self.running:
                    self.count = int(data)
                    self.count_label.config(text=f"{self.count:,} clicks")
                elif event == "countdown" and self.running:
                    self.status_label.config(text=f"●  Starting in {data}s", fg=BLUE)
                elif event == "running" and self.running:
                    self.status_label.config(text="●  Running", fg=BLUE)
                elif event == "finished":
                    self.count, reason = data
                    self.count_label.config(text=f"{self.count:,} clicks")
                    if self.running:
                        self._finish(reason)
        except queue.Empty:
            pass
        self.root.after(50, self._drain)

    def toggle(self):
        self.stop() if self.running else self.start()

    def start(self):
        if self.running:
            return
        try:
            settings = self._settings()
            save_settings(settings)
        except ValueError as exc:
            messagebox.showerror("Check your settings", str(exc))
            return
        except OSError as exc:
            messagebox.showerror("Could not save settings", str(exc))
            return
        self.run_id += 1
        self.running = True
        self.count = 0
        self.count_label.config(text="0 clicks")
        self.status_label.config(text="●  Waiting" if settings.start_delay_s else "●  Running", fg=BLUE)
        self.start_btn.config(text="Stop (Esc)", bg=RED, activebackground="#9D2B2B")
        self.stop_event = threading.Event()
        threading.Thread(target=self._run, args=(self.run_id, settings, self.stop_event),
                         daemon=True).start()

    def stop(self):
        if self.running:
            self.stop_event.set()
            self._finish("Stopped")

    def _finish(self, reason):
        self.running = False
        self.status_label.config(text=f"●  {reason}", fg=MUTED)
        self.start_btn.config(text=f"Start ({self.hotkey.upper()})",
                              bg=BLUE, activebackground="#0E55B3")

    def _run(self, run_id, settings, stop):
        count, reason = 0, "Done"
        try:
            for remaining in range(settings.start_delay_s, 0, -1):
                self.events.put((run_id, "countdown", remaining))
                if stop.wait(1):
                    return
            if settings.start_delay_s:
                self.events.put((run_id, "running", None))
            fixed = (settings.x, settings.y) if settings.position == "Fixed" else None
            actions = 0
            while not stop.is_set():
                for index in range(settings.clicks_per_action):
                    if stop.is_set():
                        break
                    click(settings.button, fixed)
                    count += 1
                    if index == 0 and settings.clicks_per_action == 2 and stop.wait(0.05):
                        break
                actions += 1
                self.events.put((run_id, "count", count))
                if settings.repeat_count and actions >= settings.repeat_count:
                    break
                if stop.wait(interval_seconds(settings)):
                    break
        except OSError as exc:
            reason = f"Error: {exc}"
        finally:
            self.events.put((run_id, "finished", (count, reason)))

    def close(self):
        if self.stop_event:
            self.stop_event.set()
        for window in (self.spot_marker, self.picker):
            if window is not None:
                window.destroy()
        self.listener.stop()
        self.root.destroy()


def main():
    if user32 is None:
        raise SystemExit("AutoClicker requires Windows.")
    root = tk.Tk()
    AutoClicker(root)
    root.mainloop()


if __name__ == "__main__":
    main()
