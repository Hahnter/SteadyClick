"""Small themed dialogs."""

from __future__ import annotations

import tkinter as tk

from .theme import Kit


def ask_text(kit: Kit, parent, title: str, prompt: str, initial: str = "",
             check=None) -> str | None:
    """Modal one-line prompt. `check(text)` may raise ValueError to reject the input."""
    win = kit.toplevel(parent, title)
    win.resizable(False, False)
    body = kit.frame(win)
    body.pack(padx=kit.px(18), pady=kit.px(14))
    kit.label(body, prompt).pack(anchor="w")
    var = tk.StringVar(value=initial)
    entry = kit.entry(body, var, 32)
    entry.configure(justify="left")
    entry.pack(fill="x", pady=kit.px((6, 4)), ipady=kit.px(3))
    error = kit.muted(body)
    error.configure(fg=kit.c["danger"])
    error.pack(anchor="w")
    result: list[str | None] = [None]

    def accept(_event=None):
        text = var.get()
        if check:
            try:
                text = check(text)
            except ValueError as exc:
                error.config(text=str(exc))
                return
        result[0] = text
        win.destroy()

    buttons = kit.frame(body)
    buttons.pack(fill="x", pady=kit.px((8, 0)))
    kit.small_button(buttons, "OK", accept, bold=True).pack(side="right")
    kit.small_button(buttons, "Cancel", win.destroy).pack(side="right", padx=kit.px((0, 6)))
    win.bind("<Return>", accept)
    win.bind("<Escape>", lambda _e: win.destroy())
    entry.focus_set()
    entry.select_range(0, "end")
    win.grab_set()
    parent.wait_window(win)
    return result[0]
