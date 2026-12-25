"""Colours, ttk styling, and the widget helpers shared by every window."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .. import winapi

FONT = "Segoe UI"

LIGHT = {
    "bg": "#F4F6F8", "card": "#FFFFFF", "ink": "#17212B", "muted": "#5B6875",
    "border": "#DCE3E9", "accent": "#1769D2", "pale": "#EAF2FD", "pale_active": "#D6E4F6",
    "button": "#1769D2", "button_active": "#0E55B3", "on_button": "#FFFFFF",
    "strip": "#E8F0FB", "strip_border": "#D6E4F6", "field": "#F8FAFC",
    "danger": "#B42F2F", "danger_button": "#C03939", "danger_active": "#9D2B2B",
    "warn": "#8A5A00", "select": "#CFE0F8", "disabled": "#8C98A4",
}
DARK = {
    "bg": "#15181C", "card": "#1E2227", "ink": "#E7EBEF", "muted": "#A3ADB8",
    "border": "#30363D", "accent": "#6CAEFF", "pale": "#23324A", "pale_active": "#2D4060",
    "button": "#1F6FD6", "button_active": "#2A7DE8", "on_button": "#FFFFFF",
    "strip": "#1A2430", "strip_border": "#2A3A4E", "field": "#171A1E",
    "danger": "#FF7B72", "danger_button": "#C03939", "danger_active": "#D24A4A",
    "warn": "#E3B341", "select": "#2D4060", "disabled": "#6E7781",
}

# (text colour, background colour) pairs that must stay readable in both themes.
TEXT_PAIRS = [("ink", "card"), ("ink", "bg"), ("muted", "card"), ("muted", "bg"),
              ("accent", "card"), ("accent", "bg"), ("accent", "pale"), ("accent", "strip"),
              ("ink", "strip"), ("muted", "strip"), ("on_button", "button"),
              ("on_button", "danger_button"), ("danger", "card"), ("warn", "strip"),
              ("ink", "field"), ("ink", "select")]


def palette(theme: str) -> dict:
    if theme == "system":
        return DARK if winapi.system_uses_dark_theme() else LIGHT
    return DARK if theme == "dark" else LIGHT


def is_dark(c: dict) -> bool:
    return c is DARK


def style_ttk(root: tk.Tk, c: dict, scale: float) -> None:
    style = ttk.Style(root)
    style.theme_use("clam")
    common = dict(background=c["card"], foreground=c["ink"], bordercolor=c["border"],
                  lightcolor=c["card"], darkcolor=c["card"], troughcolor=c["bg"],
                  arrowcolor=c["muted"], fieldbackground=c["field"])
    style.configure("TNotebook", background=c["bg"], bordercolor=c["border"], tabmargins=(0, 0, 0, 4))
    style.configure("TNotebook.Tab", background=c["bg"], foreground=c["muted"],
                    font=(FONT, 10), padding=(round(14 * scale), round(6 * scale)),
                    bordercolor=c["border"], lightcolor=c["bg"], darkcolor=c["bg"])
    # clam gives the selected tab less padding than the others, which makes it look
    # unselected. Map every state so the current tab is the larger, filled one.
    style.map("TNotebook.Tab",
              background=[("selected", c["pale"]), ("active", c["card"])],
              foreground=[("disabled", c["disabled"]), ("selected", c["accent"])],
              font=[("selected", (FONT, 10, "bold"))],
              lightcolor=[("selected", c["accent"])],
              padding=[("selected", (round(16 * scale), round(8 * scale)))])
    style.configure("TCombobox", **common, padding=round(2 * scale))
    style.map("TCombobox",
              fieldbackground=[("readonly", c["field"]), ("disabled", c["bg"])],
              foreground=[("disabled", c["disabled"]), ("readonly", c["ink"])],
              background=[("active", c["pale"]), ("readonly", c["card"])],
              selectbackground=[("readonly", c["field"])],
              selectforeground=[("readonly", c["ink"])],
              bordercolor=[("focus", c["accent"])])
    root.option_add("*TCombobox*Listbox.background", c["field"])
    root.option_add("*TCombobox*Listbox.foreground", c["ink"])
    root.option_add("*TCombobox*Listbox.selectBackground", c["select"])
    root.option_add("*TCombobox*Listbox.selectForeground", c["ink"])
    root.option_add("*TCombobox*Listbox.font", (FONT, 9))
    style.configure("Treeview", **common, rowheight=round(22 * scale), font=(FONT, 9))
    style.map("Treeview", background=[("selected", c["select"])],
              foreground=[("selected", c["ink"])])
    style.configure("Treeview.Heading", background=c["bg"], foreground=c["muted"],
                    bordercolor=c["border"], lightcolor=c["bg"], darkcolor=c["bg"],
                    font=(FONT, 9, "bold"), relief="flat")
    style.map("Treeview.Heading", background=[("active", c["pale"])])
    style.configure("Vertical.TScrollbar", **common, gripcount=0)
    style.map("Vertical.TScrollbar", background=[("active", c["pale"])])


class Tooltip:
    """A short explanation shown while the mouse rests on a widget."""

    def __init__(self, kit, widget, text):
        self.kit, self.widget, self.text = kit, widget, text
        self.timer = self.win = None
        widget.bind("<Enter>", self._wait, add="+")
        for event in ("<Leave>", "<ButtonPress>", "<Destroy>"):
            widget.bind(event, self.hide, add="+")

    def _wait(self, _event=None):
        self.hide()
        self.timer = self.widget.after(500, self.show)

    def show(self):
        self.hide()
        kit, c = self.kit, self.kit.c
        win = self.win = tk.Toplevel(self.widget, bg=c["border"])
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        tk.Label(win, text=self.text, bg=c["card"], fg=c["ink"], font=(FONT, 9), justify="left",
                 wraplength=kit.px(280), padx=kit.px(8), pady=kit.px(5)).pack(padx=1, pady=1)
        win.update_idletasks()
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + kit.px(4)
        left, _top, right, bottom = winapi.work_area(x, y)
        x = max(left, min(x, right - win.winfo_reqwidth()))
        if y + win.winfo_reqheight() > bottom:
            y = self.widget.winfo_rooty() - win.winfo_reqheight() - kit.px(4)
        win.geometry(f"+{x}+{y}")
        win.deiconify()

    def hide(self, _event=None):
        if self.timer is not None:
            self.widget.after_cancel(self.timer)
            self.timer = None
        if self.win is not None:
            self.win.destroy()
            self.win = None


class Kit:
    """Builds widgets in the current theme and scales pixel sizes for the display."""

    def __init__(self, root: tk.Tk, c: dict, scale: float):
        self.root, self.c, self.scale = root, c, scale

    def px(self, value):
        if isinstance(value, tuple):
            return tuple(self.px(v) for v in value)
        return round(value * self.scale)

    def toplevel(self, parent, title: str) -> tk.Toplevel:
        win = tk.Toplevel(parent, bg=self.c["card"])
        win.title(title)
        win.transient(parent)
        self.title_bar(win)
        return win

    def title_bar(self, win) -> None:
        win.update_idletasks()
        hwnd = winapi.user32.GetParent(win.winfo_id()) if winapi.user32 else 0
        winapi.set_dark_title_bar(hwnd, is_dark(self.c))

    def label(self, parent, text="", size=10, color=None, bold=False, bg=None, **kw):
        return tk.Label(parent, text=text, bg=bg or self.c["card"], fg=color or self.c["ink"],
                        font=(FONT, size, "bold" if bold else "normal"), **kw)

    def muted(self, parent, text="", bg=None):
        return self.label(parent, text, 9, self.c["muted"], bg=bg)

    def frame(self, parent, bg=None, **kw):
        return tk.Frame(parent, bg=bg or self.c["card"], **kw)

    def card(self, parent, title, note=""):
        outer = tk.Frame(parent, bg=self.c["card"], highlightbackground=self.c["border"],
                         highlightthickness=1)
        inner = self.frame(outer)
        inner.pack(fill="x", padx=self.px(16), pady=self.px((8, 10)))
        heading = self.frame(inner)
        heading.pack(fill="x", pady=self.px((0, 6)))
        outer.title = self.label(heading, title, 11, bold=True)
        outer.title.pack(side="left")
        if note:
            self.muted(heading, note).pack(side="right")
        content = self.frame(inner)
        content.pack(fill="x")
        outer.name, outer.heading, outer.content = title, heading, content
        return outer, content

    def make_collapsible(self, outer, on_toggle):
        """Give a card a second heading: a button to open it and a one-line summary."""
        outer.bar = self.frame(outer.heading.master)
        outer.toggle = tk.Button(
            outer.bar, command=lambda: on_toggle(outer), bg=self.c["card"], fg=self.c["ink"],
            activebackground=self.c["card"], activeforeground=self.c["accent"], relief="flat",
            bd=0, padx=0, pady=0, cursor="hand2", font=(FONT, 11, "bold"))
        outer.toggle.pack(side="left")
        outer.summary = self.muted(outer.bar)
        outer.summary.config(cursor="hand2")
        outer.summary.pack(side="right")
        for widget in (outer.bar, outer.summary):
            widget.bind("<Button-1>", lambda _e: on_toggle(outer))

    def set_card(self, outer, collapsible: bool, opened: bool):
        """Show a plain card, or a collapsible one that is open or closed."""
        for widget in (outer.heading, outer.bar, outer.content):
            widget.pack_forget()
        gap = self.px((0, 6))
        if collapsible:
            outer.toggle.config(text=f"{'▾' if opened else '▸'}  {outer.name}")
            outer.bar.pack(fill="x", pady=gap if opened else 0)
        else:
            outer.heading.pack(fill="x", pady=gap)
        if opened or not collapsible:
            outer.content.pack(fill="x")

    def field_label(self, parent, text, tip=""):
        """A row's label, at a fixed width so the fields after it line up."""
        label = self.muted(parent, text)
        label.config(width=12, anchor="w")
        label.pack(side="left")
        if tip:
            self.tip(label, tip)
        return label

    def tip(self, widget, text):
        Tooltip(self, widget, text)

    def row(self, parent, pady=(0, 0)):
        frame = self.frame(parent)
        frame.pack(fill="x", pady=self.px(pady))
        return frame

    def entry(self, parent, variable, width, on_change=None):
        c = self.c
        widget = tk.Entry(parent, textvariable=variable, width=width, justify="center",
                          font=(FONT, 10), bg=c["field"], fg=c["ink"], relief="flat",
                          insertbackground=c["ink"], highlightthickness=1,
                          highlightbackground=c["border"], highlightcolor=c["accent"],
                          disabledbackground=c["bg"], disabledforeground=c["disabled"])
        if on_change:
            widget.bind("<FocusOut>", lambda _e: on_change())
        return widget

    def mark_entry(self, widget, bad: bool) -> None:
        c = self.c
        widget.config(highlightbackground=c["danger"] if bad else c["border"],
                      highlightcolor=c["danger"] if bad else c["accent"],
                      fg=c["danger"] if bad else c["ink"])

    def check(self, parent, text, variable, command=None, bg=None, color=None):
        bg = bg or self.c["card"]
        return tk.Checkbutton(parent, text=text, variable=variable, command=command, bg=bg,
                              activebackground=bg, fg=color or self.c["ink"],
                              activeforeground=color or self.c["ink"], selectcolor=self.c["field"],
                              disabledforeground=self.c["disabled"], font=(FONT, 9), bd=0)

    def radio(self, parent, text, variable, value, command=None):
        c = self.c
        return tk.Radiobutton(parent, text=text, variable=variable, value=value, command=command,
                              bg=c["card"], activebackground=c["card"], fg=c["ink"],
                              activeforeground=c["ink"], selectcolor=c["field"],
                              disabledforeground=c["disabled"], font=(FONT, 9), bd=0)

    def small_button(self, parent, text, command, bold=False):
        c = self.c
        return tk.Button(parent, text=text, command=command, bg=c["pale"], fg=c["accent"],
                         activebackground=c["pale_active"], activeforeground=c["accent"],
                         disabledforeground=c["disabled"], relief="flat", bd=0, cursor="hand2",
                         font=(FONT, 9, "bold" if bold else "normal"),
                         padx=self.px(8), pady=self.px(3))

    def link(self, parent, text, command, bg=None):
        bg = bg or self.c["bg"]
        return tk.Button(parent, text=text, command=command, bg=bg, fg=self.c["accent"],
                         activebackground=bg, activeforeground=self.c["accent"], relief="flat",
                         bd=0, cursor="hand2", font=(FONT, 9))

    def combo(self, parent, values, width, on_select=None):
        box = ttk.Combobox(parent, values=list(values), state="readonly", width=width,
                           font=(FONT, 9))
        if on_select:
            box.bind("<<ComboboxSelected>>", lambda _e: on_select())
        return box

    def menu(self, parent) -> tk.Menu:
        c = self.c
        return tk.Menu(parent, tearoff=False, bg=c["card"], fg=c["ink"],
                       activebackground=c["select"], activeforeground=c["ink"],
                       disabledforeground=c["disabled"], bd=0, font=(FONT, 9))
