"""Sequence editor: a list of steps with add, record, edit and reorder."""

from __future__ import annotations

from dataclasses import replace
import tkinter as tk
from tkinter import ttk

from ..config import MAX_STEPS, Step, check_step
from ..recorder import Recorder

BUTTON_NAMES = {"Left": "Left", "Right": "Right", "Middle": "Middle", "Back": "Back (X1)",
                "Forward": "Forward (X2)"}
TYPE_NAMES = {"single": "Single", "double": "Double", "triple": "Triple", "hold": "Hold"}
COLUMNS = (("n", "Step", 44), ("x", "X", 64), ("y", "Y", 64), ("button", "Button", 96),
           ("type", "Click", 110), ("wait", "Wait after", 96))


class SequenceEditor:
    def __init__(self, host):
        self.host = host
        kit = self.kit = host.kit
        c = kit.c
        self.recorder: Recorder | None = None
        win = self.win = kit.toplevel(host.root, "Sequence")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.minsize(kit.px(640), kit.px(440))
        body = kit.frame(win)
        body.pack(fill="both", expand=True, padx=kit.px(16), pady=kit.px(14))

        self.note = kit.muted(body)
        self.note.pack(anchor="w", pady=kit.px((0, 8)))

        middle = kit.frame(body)
        middle.pack(fill="both", expand=True)
        tree_box = kit.frame(middle)
        tree_box.pack(side="left", fill="both", expand=True)
        self.tree = ttk.Treeview(tree_box, columns=[k for k, _t, _w in COLUMNS], show="headings",
                                 selectmode="browse", height=10)
        for key, title, width in COLUMNS:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=kit.px(width), anchor="center", stretch=key == "type")
        scroll = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._load_form())

        side = kit.frame(middle)
        side.pack(side="left", fill="y", padx=kit.px((12, 0)))
        self.buttons = {}
        for key, text, command in (("add", "Add step", self.add_step),
                                   ("record", "Record", self.toggle_record),
                                   ("duplicate", "Duplicate", self.duplicate),
                                   ("remove", "Remove", self.remove),
                                   ("up", "Move up", lambda: self.move(-1)),
                                   ("down", "Move down", lambda: self.move(1)),
                                   ("show", "Show spot", self.show),
                                   ("clear", "Clear all", self.clear)):
            button = kit.small_button(side, text, command)
            button.pack(fill="x", pady=kit.px((0, 6)))
            self.buttons[key] = button

        form = kit.frame(body, highlightbackground=c["border"], highlightthickness=1)
        form.pack(fill="x", pady=kit.px((12, 0)))
        inner = kit.frame(form)
        inner.pack(fill="x", padx=kit.px(12), pady=kit.px(10))
        self.vars = {name: tk.StringVar() for name in ("x", "y", "hold", "wait")}
        r = kit.row(inner)
        kit.muted(r, "X").pack(side="left", padx=kit.px((0, 4)))
        kit.entry(r, self.vars["x"], 7).pack(side="left")
        kit.muted(r, "Y").pack(side="left", padx=kit.px((10, 4)))
        kit.entry(r, self.vars["y"], 7).pack(side="left")
        self.pick_btn = kit.small_button(r, "Pick on screen", self.pick_for_selected)
        self.pick_btn.pack(side="left", padx=kit.px((12, 0)))
        kit.muted(r, "Wait after").pack(side="left", padx=kit.px((18, 4)))
        kit.entry(r, self.vars["wait"], 8).pack(side="left")
        kit.muted(r, "ms").pack(side="left", padx=kit.px((4, 0)))
        r = kit.row(inner, (8, 0))
        kit.muted(r, "Button").pack(side="left", padx=kit.px((0, 4)))
        self.button_box = kit.combo(r, BUTTON_NAMES.values(), 12)
        self.button_box.pack(side="left")
        kit.muted(r, "Click").pack(side="left", padx=kit.px((12, 4)))
        self.type_box = kit.combo(r, TYPE_NAMES.values(), 8, self._type_changed)
        self.type_box.pack(side="left")
        kit.muted(r, "Hold").pack(side="left", padx=kit.px((12, 4)))
        self.hold_entry = kit.entry(r, self.vars["hold"], 7)
        self.hold_entry.pack(side="left")
        kit.muted(r, "ms").pack(side="left", padx=kit.px((4, 0)))
        self.apply_btn = kit.small_button(r, "Apply", self.apply, bold=True)
        self.apply_btn.pack(side="right")

        bottom = kit.frame(body)
        bottom.pack(fill="x", pady=kit.px((10, 0)))
        self.status = kit.muted(bottom)
        self.status.pack(side="left")
        kit.small_button(bottom, "Close", self.close).pack(side="right")

        self.refresh(select=0)
        win.geometry(f"{kit.px(700)}x{kit.px(480)}")

    # Data ---------------------------------------------------------------

    @property
    def steps(self) -> list[Step]:
        return self.host.sequence

    def commit(self, steps: list[Step], select: int | None = None) -> None:
        self.host.set_sequence(steps)
        self.refresh(select)

    def selected(self) -> int | None:
        chosen = self.tree.selection()
        return int(chosen[0]) if chosen else None

    def refresh(self, select: int | None = None) -> None:
        self.tree.delete(*self.tree.get_children())
        for i, step in enumerate(self.steps):
            kind = TYPE_NAMES[step.click_type]
            if step.click_type == "hold":
                kind = f"Hold {step.hold_ms:,} ms"
            self.tree.insert("", "end", iid=str(i), values=(
                i + 1, step.x, step.y, BUTTON_NAMES[step.button], kind, f"{step.delay_ms:,} ms"))
        if select is not None and self.steps:
            select = max(0, min(select, len(self.steps) - 1))
            self.tree.selection_set(str(select))
            self.tree.see(str(select))
        self.note.config(text=self.host.coordinate_note())
        self._update_buttons()
        self._load_form()

    def _update_buttons(self) -> None:
        has, sel = bool(self.steps), self.selected() is not None
        recording = self.recorder is not None
        locked = recording or self.host.running
        for key, enabled in (("add", not locked), ("record", not self.host.running),
                             ("duplicate", sel and not locked), ("remove", sel and not locked),
                             ("up", sel and not locked), ("down", sel and not locked),
                             ("show", sel and not recording), ("clear", has and not locked)):
            self.buttons[key].config(state="normal" if enabled else "disabled")
        self.buttons["record"].config(text="Stop recording" if recording else "Record")
        self.apply_btn.config(state="normal" if sel and not locked else "disabled")
        self.pick_btn.config(state="normal" if sel and not locked else "disabled")

    def _load_form(self) -> None:
        index = self.selected()
        self._update_buttons()
        if index is None:
            for var in self.vars.values():
                var.set("")
            self.button_box.set("")
            self.type_box.set("")
            return
        step = self.steps[index]
        self.vars["x"].set(str(step.x))
        self.vars["y"].set(str(step.y))
        self.vars["hold"].set(str(step.hold_ms))
        self.vars["wait"].set(str(step.delay_ms))
        self.button_box.set(BUTTON_NAMES[step.button])
        self.type_box.set(TYPE_NAMES[step.click_type])
        self._type_changed()

    def _type_changed(self) -> None:
        hold = self.type_box.get() == TYPE_NAMES["hold"]
        self.hold_entry.config(state="normal" if hold else "disabled")

    # Actions ------------------------------------------------------------

    def apply(self) -> None:
        index = self.selected()
        if index is None:
            return
        try:
            values = {k: int(v.get().strip().replace(",", "")) for k, v in self.vars.items()}
        except ValueError:
            self.say("Enter whole numbers for X, Y, hold and wait.", error=True)
            return
        names = {v: k for k, v in BUTTON_NAMES.items()}
        types = {v: k for k, v in TYPE_NAMES.items()}
        step = Step(values["x"], values["y"], names.get(self.button_box.get(), "Left"),
                    types.get(self.type_box.get(), "single"), values["hold"], values["wait"])
        try:
            check_step(step)
        except ValueError as exc:
            self.say(str(exc), error=True)
            return
        steps = list(self.steps)
        steps[index] = step
        self.commit(steps, index)
        self.say(f"Step {index + 1} updated.")

    def add_step(self) -> None:
        if len(self.steps) >= MAX_STEPS:
            self.say(f"A sequence can have up to {MAX_STEPS:,} steps.", error=True)
            return

        def picked(point):
            if point is None:
                return
            index = self.selected()
            at = len(self.steps) if index is None else index + 1
            steps = list(self.steps)
            steps.insert(at, Step(*point))
            self.commit(steps, at)
            self.say(f"Added step {at + 1}.")

        self.host.pick_point("Click the spot for the new step.  Esc cancels.", picked,
                             extra_hide=[self.win])

    def pick_for_selected(self) -> None:
        index = self.selected()
        if index is None:
            return

        def picked(point):
            if point is None:
                return
            steps = list(self.steps)
            steps[index] = replace(steps[index], x=point[0], y=point[1])
            self.commit(steps, index)

        self.host.pick_point("Click the new spot for this step.  Esc cancels.", picked,
                             extra_hide=[self.win])

    def duplicate(self) -> None:
        index = self.selected()
        if index is not None and len(self.steps) < MAX_STEPS:
            steps = list(self.steps)
            steps.insert(index + 1, steps[index])
            self.commit(steps, index + 1)

    def remove(self) -> None:
        index = self.selected()
        if index is not None:
            steps = list(self.steps)
            del steps[index]
            self.commit(steps, index)

    def move(self, offset: int) -> None:
        index = self.selected()
        if index is None or not 0 <= index + offset < len(self.steps):
            return
        steps = list(self.steps)
        steps[index], steps[index + offset] = steps[index + offset], steps[index]
        self.commit(steps, index + offset)

    def clear(self) -> None:
        if self.steps and self.host.confirm("Remove every step from this sequence?",
                                            parent=self.win):
            self.commit([])

    def show(self) -> None:
        index = self.selected()
        if index is not None:
            step = self.steps[index]
            self.host.show_point(step.x, step.y)

    # Recording ------------------------------------------------------------

    def toggle_record(self) -> None:
        if self.recorder is None:
            self.start_recording()
        else:
            self.stop_recording()

    def start_recording(self) -> None:
        to_local, problem = self.host.recording_frame()
        if problem:
            self.say(problem, error=True)
            return
        rects = self.host.own_window_rects()

        def ignore(x, y):
            return any(left <= x < right and top <= y < bottom
                       for left, top, right, bottom in rects)

        self.recorder = Recorder(ignore, to_local)
        self.recorder.start()
        self.say("Recording. Click anywhere to add steps. Esc or Stop recording finishes.")
        self._update_buttons()

    def stop_recording(self) -> None:
        recorder, self.recorder = self.recorder, None
        if recorder is None:
            return
        new = recorder.stop()
        room = MAX_STEPS - len(self.steps)
        steps = list(self.steps) + new[:room]
        self.commit(steps, len(steps) - 1 if new else None)
        self.say(f"Recorded {min(len(new), room)} step{'s' * (len(new) != 1)}." if new
                 else "Nothing was recorded.")

    # Window -------------------------------------------------------------

    def say(self, text: str, error: bool = False) -> None:
        self.status.config(text=text, fg=self.kit.c["danger"] if error else self.kit.c["muted"])

    def close(self) -> None:
        self.stop_recording()
        self.win.destroy()
        self.host.editor_closed()
