"""Sequence editor: a list of steps with add, record, edit and reorder."""

from __future__ import annotations

from dataclasses import replace
import tkinter as tk
from tkinter import ttk

from ..config import MAX_STEPS, Step, check_field, check_step
from ..recorder import Recorder

BUTTON_NAMES = {"Left": "Left", "Right": "Right", "Middle": "Middle", "Back": "Back (X1)",
                "Forward": "Forward (X2)"}
TYPE_NAMES = {"single": "Click", "double": "Double-click", "triple": "Triple-click", "hold": "Hold",
              "scroll_down": "Scroll down", "scroll_up": "Scroll up", "drag": "Drag"}
# form field -> step field
NUMBERS = {"x": "x", "y": "y", "wait": "delay_ms", "repeat": "repeat", "hold": "hold_ms",
           "amount": "amount", "to_x": "to_x", "to_y": "to_y"}
# number fields that only some actions use
USED_BY = {"hold": ("hold", "drag"), "amount": ("scroll_down", "scroll_up"),
           "to_x": ("drag",), "to_y": ("drag",)}
DRAG_MS = 300
COLUMNS = (("n", "Step", 44), ("name", "Name", 120), ("x", "X", 64), ("y", "Y", 64), ("button", "Button", 96),
           ("type", "Action", 130), ("wait", "Wait after", 96))


MAX_UNDO = 100


def moved(count: int, chosen: list[int], offset: int) -> list[int]:
    """The new order when the chosen steps move up or down one place together."""
    order = list(range(count))
    for i in chosen if offset < 0 else reversed(chosen):
        if not 0 <= i + offset < count or order[i + offset] in chosen:
            continue
        order[i], order[i + offset] = order[i + offset], order[i]
    return order


def drop_index(start: int, gap: int) -> int:
    """Where a step ends up when dropped in a gap (0 = above the first step)."""
    return gap - 1 if gap > start else gap


class SequenceEditor:
    def __init__(self, host):
        self.host = host
        kit = self.kit = host.kit
        c = kit.c
        self.recorder: Recorder | None = None
        win = self.win = kit.toplevel(host.root, "Sequence")
        win.protocol("WM_DELETE_WINDOW", self.request_close)
        win.minsize(kit.px(720), kit.px(500))
        body = kit.frame(win)
        body.pack(fill="both", expand=True, padx=kit.px(16), pady=kit.px(14))

        self.note = kit.muted(body)
        self.note.pack(anchor="w", pady=kit.px((0, 8)))

        middle = kit.frame(body)
        middle.pack(fill="both", expand=True)
        tree_box = kit.frame(middle)
        tree_box.pack(side="left", fill="both", expand=True)
        self.tree = ttk.Treeview(tree_box, columns=[k for k, _t, _w in COLUMNS], show="headings",
                                 selectmode="extended", height=10)
        for key, title, width in COLUMNS:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=kit.px(width), anchor="w" if key == "name" else "center",
                             stretch=key == "name")
        scroll = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._selection_changed())
        self.tree.bind("<ButtonPress-1>", self._drag_start, add="+")
        self.tree.bind("<B1-Motion>", self._drag_move, add="+")
        self.tree.bind("<ButtonRelease-1>", self._drag_end, add="+")
        self.drag: int | None = None  # the step being dragged
        self.gap: int | None = None  # where it would land
        self.drop_line = tk.Frame(self.tree, bg=c["accent"], height=kit.px(2))
        self.undone: list[list[Step]] = []
        self.history: list[list[Step]] = []
        self.known = tuple(host.sequence)

        def key(widget, names, action):
            def run(_event):
                if not self.locked:
                    action()
                return "break"
            for name in names:
                widget.bind(name, run)

        key(self.tree, ("<Delete>",), self.remove)
        key(self.tree, ("<Control-a>", "<Control-A>"),
            lambda: self.tree.selection_set(self.tree.get_children()))
        key(self.tree, ("<Control-d>", "<Control-D>"), self.duplicate)
        key(self.tree, ("<Alt-Up>",), lambda: self.move(-1))
        key(self.tree, ("<Alt-Down>",), lambda: self.move(1))
        key(win, ("<Control-z>", "<Control-Z>"), self.undo)
        key(win, ("<Control-y>", "<Control-Y>"), self.redo)

        side = kit.frame(middle)
        side.pack(side="left", fill="y", padx=kit.px((12, 0)))
        self.buttons = {}
        for row in ((("add", "Add step", self.add_step, ""),),
                    (("record", "Record", self.toggle_record, ""),),
                    (("duplicate", "Duplicate", self.duplicate, "Ctrl+D"),),
                    (("remove", "Remove", self.remove, "Delete"),),
                    (("up", "Up", lambda: self.move(-1), "Alt+Up, or drag one step"),
                     ("down", "Down", lambda: self.move(1), "Alt+Down, or drag one step")),
                    (("undo", "Undo", self.undo, "Ctrl+Z"), ("redo", "Redo", self.redo, "Ctrl+Y")),
                    (("show", "Show spot", self.show, ""),),
                    (("all", "Show all", self.show_all,
                      "Number every step on screen for a few seconds"),),
                    (("clear", "Clear all", self.clear, ""),)):
            line = kit.frame(side)
            line.pack(fill="x", pady=kit.px((0, 6)))
            for column, (name, text, command, tip) in enumerate(row):
                button = kit.small_button(line, text, command)
                button.grid(row=0, column=column, sticky="ew",
                            padx=kit.px((4, 0)) if column else 0)
                line.columnconfigure(column, weight=1, uniform="half")
                if tip:
                    kit.tip(button, tip)
                self.buttons[name] = button

        form = kit.frame(body, highlightbackground=c["border"], highlightthickness=1)
        form.pack(fill="x", pady=kit.px((12, 0)))
        inner = kit.frame(form)
        inner.pack(fill="x", padx=kit.px(12), pady=kit.px(10))
        self.vars = {name: tk.StringVar() for name in ("name", *NUMBERS)}
        self.loaded: list[int] = []  # the steps the form is showing
        self.shown: dict[str, str] = {}  # what the form held when it was loaded or saved
        r = kit.row(inner)
        kit.muted(r, "Name").pack(side="left", padx=kit.px((0, 4)))
        self.name_entry = kit.entry(r, self.vars["name"], 16, self.flush)
        self.name_entry.config(justify="left")
        self.name_entry.pack(side="left")
        kit.muted(r, "X").pack(side="left", padx=kit.px((12, 4)))
        self.x_entry = kit.entry(r, self.vars["x"], 7, self.flush)
        self.x_entry.pack(side="left")
        kit.muted(r, "Y").pack(side="left", padx=kit.px((10, 4)))
        self.y_entry = kit.entry(r, self.vars["y"], 7, self.flush)
        self.y_entry.pack(side="left")
        self.pick_btn = kit.small_button(r, "Pick spot", self.pick_for_selected)
        self.pick_btn.pack(side="left", padx=kit.px((12, 0)))
        kit.muted(r, "Wait after").pack(side="left", padx=kit.px((18, 4)))
        self.wait_entry = kit.entry(r, self.vars["wait"], 8, self.flush)
        self.wait_entry.pack(side="left")
        kit.muted(r, "ms").pack(side="left", padx=kit.px((4, 0)))
        r = kit.row(inner, (8, 0))
        kit.muted(r, "Action").pack(side="left", padx=kit.px((0, 4)))
        self.type_box = kit.combo(r, TYPE_NAMES.values(), 12, self._type_picked)
        self.type_box.pack(side="left")
        kit.muted(r, "Button").pack(side="left", padx=kit.px((12, 4)))
        self.button_box = kit.combo(r, BUTTON_NAMES.values(), 12, self.flush)
        self.button_box.pack(side="left")
        kit.muted(r, "Repeat").pack(side="left", padx=kit.px((12, 4)))
        self.repeat_entry = kit.entry(r, self.vars["repeat"], 5, self.flush)
        self.repeat_entry.pack(side="left")
        kit.tip(self.repeat_entry, "How many times to do this step before the next one. "
                "The wait applies each time.")
        kit.muted(r, "times").pack(side="left", padx=kit.px((4, 0)))
        kit.muted(r, "Saved automatically").pack(side="right")
        # Only the parts the chosen action uses are shown.
        r = self.extra_row = kit.frame(inner)
        self.amount_part, self.end_part, self.hold_part = (kit.frame(r) for _ in range(3))
        r = self.amount_part
        kit.muted(r, "Scroll by").pack(side="left", padx=kit.px((0, 4)))
        self.amount_entry = kit.entry(r, self.vars["amount"], 5, self.flush)
        self.amount_entry.pack(side="left")
        kit.muted(r, "wheel notches").pack(side="left", padx=kit.px((4, 0)))
        r = self.end_part
        kit.muted(r, "Drag to X").pack(side="left", padx=kit.px((0, 4)))
        self.to_x_entry = kit.entry(r, self.vars["to_x"], 7, self.flush)
        self.to_x_entry.pack(side="left")
        kit.muted(r, "Y").pack(side="left", padx=kit.px((10, 4)))
        self.to_y_entry = kit.entry(r, self.vars["to_y"], 7, self.flush)
        self.to_y_entry.pack(side="left")
        self.pick_end_btn = kit.small_button(r, "Pick end", self.pick_end)
        self.pick_end_btn.pack(side="left", padx=kit.px((12, 18)))
        r = self.hold_part
        self.hold_label = kit.muted(r, "Hold for")
        self.hold_label.pack(side="left", padx=kit.px((0, 4)))
        self.hold_entry = kit.entry(r, self.vars["hold"], 7, self.flush)
        self.hold_entry.pack(side="left")
        kit.muted(r, "ms").pack(side="left", padx=kit.px((4, 0)))
        for entry in (self.name_entry, self.x_entry, self.y_entry, self.wait_entry,
                      self.repeat_entry, self.amount_entry, self.to_x_entry, self.to_y_entry,
                      self.hold_entry):
            entry.bind("<Return>", lambda _e: self.flush())

        bottom = kit.frame(body)
        bottom.pack(fill="x", pady=kit.px((10, 0)))
        self.status = kit.muted(bottom)
        self.status.pack(side="left")
        kit.small_button(bottom, "Close", self.request_close).pack(side="right")

        self.refresh(select=0)
        win.geometry(f"{kit.px(800)}x{kit.px(570)}")

    # Data ---------------------------------------------------------------

    @property
    def steps(self) -> list[Step]:
        return self.host.sequence

    @property
    def locked(self) -> bool:
        return self.recorder is not None or self.host.running

    def commit(self, steps: list[Step], select=None) -> None:
        self._store(steps)
        self.refresh(select)

    def _store(self, steps: list[Step]) -> None:
        """Change the sequence, remembering the old one for Undo."""
        if list(steps) != self.steps:
            self.history = [*self.history[1 - MAX_UNDO:], list(self.steps)]
            self.undone.clear()
        self._replace(steps)

    def _replace(self, steps: list[Step]) -> None:
        self.known = tuple(steps)
        self.host.set_sequence(steps)

    def undo(self) -> None:
        if not self.flush():
            self._load_form()  # drop the invalid edit, which was never saved
            self.say("Edit undone.")
            return
        self._time_travel(self.history, self.undone, "Undone.")

    def redo(self) -> None:
        if self.flush():
            self._time_travel(self.undone, self.history, "Redone.")

    def _time_travel(self, source, target, message) -> None:
        if not source:
            return
        before, after = list(self.steps), source.pop()
        target.append(before)
        self._replace(after)
        changed = next((i for i, pair in enumerate(zip(before, after)) if pair[0] != pair[1]),
                       min(len(before), len(after)))
        self.refresh(changed)
        self.say(message)

    def selection(self) -> list[int]:
        return sorted(map(int, self.tree.selection()))

    def selected(self) -> int | None:
        """The first selected step."""
        chosen = self.selection()
        return chosen[0] if chosen else None

    def refresh(self, select=None) -> None:
        """Redraw the list. `select` is one step's index, or several."""
        if tuple(self.steps) != self.known:  # changed elsewhere, e.g. another profile
            self.known = tuple(self.steps)
            self.history.clear()
            self.undone.clear()
        self._drag_cancel()
        self.tree.delete(*self.tree.get_children())
        for i, step in enumerate(self.steps):
            self.tree.insert("", "end", iid=str(i), values=self._row(i, step))
        if select is not None and self.steps:
            last = len(self.steps) - 1
            chosen = [str(max(0, min(i, last)))
                      for i in (select if isinstance(select, (list, range)) else [select])]
            self.tree.selection_set(chosen)
            if chosen:
                self.tree.focus(chosen[0])
                self.tree.see(chosen[-1])
                self.tree.see(chosen[0])
        self.note.config(text=self.host.coordinate_note())
        self._update_buttons()
        self._load_form()

    @staticmethod
    def _row(index: int, step: Step) -> tuple:
        kind = TYPE_NAMES[step.click_type]
        if step.click_type == "hold":
            kind = f"Hold {step.hold_ms:,} ms"
        elif step.click_type in USED_BY["amount"]:
            kind += f" {step.amount}"
        elif step.click_type == "drag":
            kind = f"Drag to {step.to_x}, {step.to_y}"
        if step.repeat > 1:
            kind += f" ×{step.repeat:,}"
        button = "" if step.click_type in USED_BY["amount"] else BUTTON_NAMES[step.button]
        return (index + 1, step.name, step.x, step.y, button, kind,
                f"{step.delay_ms:,} ms")

    def _update_buttons(self) -> None:
        has, count = bool(self.steps), len(self.selection())
        sel, one = count > 0, count == 1
        recording = self.recorder is not None
        locked = self.locked
        for key, enabled in (("add", not locked), ("record", not self.host.running),
                             ("duplicate", sel and not locked), ("remove", sel and not locked),
                             ("up", sel and not locked), ("down", sel and not locked),
                             ("show", one and not recording), ("clear", has and not locked),
                             ("all", has and not locked),
                             ("undo", bool(self.history) and not locked),
                             ("redo", bool(self.undone) and not locked)):
            self.buttons[key].config(state="normal" if enabled else "disabled")
        self.buttons["record"].config(text="Stop recording" if recording else "Record")
        editable = sel and not locked
        # Spots and names belong to one step. The rest can be set for several at once.
        for widget in (self.pick_btn, self.pick_end_btn, self.name_entry, self.x_entry,
                       self.y_entry, self.to_x_entry, self.to_y_entry):
            widget.config(state="normal" if editable and one else "disabled")
        for widget in (self.wait_entry, self.repeat_entry, self.amount_entry, self.hold_entry):
            widget.config(state="normal" if editable else "disabled")
        for box in (self.button_box, self.type_box):
            box.config(state="readonly" if editable else "disabled")
        self._type_changed()

    def _load_form(self) -> None:
        """Show the selected steps. A value they don't share is left blank."""
        self.loaded = self.selection()
        steps = [self.steps[i] for i in self.loaded]

        def shared(values) -> str:
            values = set(values)
            return str(values.pop()) if len(values) == 1 else ""

        self.vars["name"].set(shared(s.name for s in steps))
        for name, field in NUMBERS.items():
            self.vars[name].set(shared(getattr(s, field) for s in steps))
        self.button_box.set(shared(BUTTON_NAMES[s.button] for s in steps))
        self.type_box.set(shared(TYPE_NAMES[s.click_type] for s in steps))
        self.shown = self._form()
        self._update_buttons()
        if len(steps) > 1:
            self.say(f"{len(steps)} steps selected. Changes apply to all of them.")
        elif self.status.cget("text").endswith("apply to all of them."):
            self.say("")

    def _form(self) -> dict[str, str]:
        return {**{name: var.get().strip() for name, var in self.vars.items()},
                "button": self.button_box.get(), "type": self.type_box.get()}

    def _type(self) -> str:
        """The action shown in the form, or "" when the selected steps differ."""
        return next((k for k, v in TYPE_NAMES.items() if v == self.type_box.get()), "")

    def _type_changed(self) -> None:
        """Show only the fields this action uses."""
        kind = self._type()
        for part in (self.extra_row, self.amount_part, self.end_part, self.hold_part):
            part.pack_forget()
        for part, name in ((self.amount_part, "amount"), (self.end_part, "to_x"),
                           (self.hold_part, "hold")):
            if kind in USED_BY[name]:
                part.pack(side="left")
                self.extra_row.pack(fill="x", pady=self.kit.px((8, 0)))
        self.hold_label.config(text="over" if kind == "drag" else "Hold for")
        if kind in USED_BY["amount"]:
            self.button_box.config(state="disabled")
        elif str(self.type_box.cget("state")) == "readonly":
            self.button_box.config(state="readonly")

    def _type_picked(self) -> None:
        if self._type() == "drag" and self.shown["type"] != TYPE_NAMES["drag"]:
            self._make_drag()
            return
        self._type_changed()
        self.flush()

    def _make_drag(self) -> None:
        """A drag needs an end, so ask for it before changing the step."""
        self.type_box.set(self.shown["type"])
        if len(self.loaded) != 1:
            self.say("Select one step to turn it into a drag.", error=True)
            return
        self.pick_end()

    def _selection_changed(self) -> None:
        if self.selection() == self.loaded:
            self._update_buttons()  # keep whatever is being typed
        elif self.flush():
            self._load_form()
        else:
            self.tree.selection_set([str(i) for i in self.loaded])  # stay until it's fixed

    # Actions ------------------------------------------------------------

    def flush(self) -> bool:
        """Save what was edited into the selected steps. False means a value needs fixing."""
        chosen = self.loaded
        if (not chosen or chosen[-1] >= len(self.steps) or self.recorder
                or self.host.running):
            return True
        kind = self._type()
        for name, types in USED_BY.items():
            if kind not in types:
                self.vars[name].set(self.shown[name])  # hidden, so don't complain about it
        form = self._form()
        edited = {name: text for name, text in form.items() if text != self.shown[name]}
        changes = {}
        for name, text in edited.items():
            if name in NUMBERS:
                try:
                    changes[NUMBERS[name]] = int(text.replace(",", ""))
                except ValueError:
                    self.say("Enter a whole number.", error=True)
                    return False
        if "name" in edited:
            changes["name"] = " ".join(edited["name"].split())
        if "button" in edited:
            changes["button"] = next(k for k, v in BUTTON_NAMES.items() if v == form["button"])
        if "type" in edited:
            changes["click_type"] = kind
        steps = list(self.steps)
        for i in chosen:
            steps[i] = replace(steps[i], **changes)
            try:
                check_step(steps[i])
            except ValueError as exc:
                self.say(str(exc), error=True)
                return False
        self.shown = form
        if steps == self.steps:
            return True
        self._store(steps)
        self._update_buttons()
        for i in chosen:
            self.tree.item(str(i), values=self._row(i, steps[i]))
        self.say(f"Step {chosen[0] + 1} saved." if len(chosen) == 1
                 else f"{len(chosen)} steps saved.")
        return True

    def add_step(self) -> None:
        if not self.flush():
            return
        if len(self.steps) >= MAX_STEPS:
            self.say(f"A sequence can have up to {MAX_STEPS:,} steps.", error=True)
            return

        def picked(point):
            if point is None:
                return
            chosen = self.selection()
            at = chosen[-1] + 1 if chosen else len(self.steps)
            steps = list(self.steps)
            steps.insert(at, Step(*point))
            self.commit(steps, at)
            self.say(f"Added step {at + 1}.")

        self.host.pick_point("Click the spot for the new step. Esc cancels.", picked,
                             extra_hide=[self.win])

    def pick_for_selected(self) -> None:
        index = self.selected()
        if index is None or not self.flush():
            return

        def picked(point):
            if point is None:
                return
            steps = list(self.steps)
            steps[index] = replace(steps[index], x=point[0], y=point[1])
            self.commit(steps, index)

        self.host.pick_point("Click the new spot for this step. Esc cancels.", picked,
                             extra_hide=[self.win])

    def pick_end(self) -> None:
        """Choose where the selected step's drag ends, making it a drag if it isn't one."""
        index = self.selected()
        if index is None or not self.flush():
            return

        def picked(point):
            if point is None:
                return
            steps = list(self.steps)
            step = steps[index]
            if step.click_type != "drag":
                step = replace(step, click_type="drag", hold_ms=max(step.hold_ms, DRAG_MS))
            steps[index] = replace(step, to_x=point[0], to_y=point[1])
            self.commit(steps, index)

        self.host.pick_point("Click where the drag should end. Esc cancels.", picked,
                             extra_hide=[self.win])

    def duplicate(self) -> None:
        chosen = self.selection()
        if not chosen or not self.flush():
            return
        if len(self.steps) + len(chosen) > MAX_STEPS:
            self.say(f"A sequence can have up to {MAX_STEPS:,} steps.", error=True)
            return
        steps, at = list(self.steps), chosen[-1] + 1
        steps[at:at] = [steps[i] for i in chosen]
        self.commit(steps, range(at, at + len(chosen)))

    def remove(self) -> None:
        chosen = self.selection()
        if chosen:
            self.commit([s for i, s in enumerate(self.steps) if i not in chosen], chosen[0])

    def move(self, offset: int) -> None:
        chosen = self.selection()
        if not chosen or not self.flush():
            return
        order = moved(len(self.steps), chosen, offset)
        if order != list(range(len(order))):
            self.commit([self.steps[i] for i in order], [order.index(i) for i in chosen])

    # Dragging -----------------------------------------------------------

    def _drag_start(self, event) -> None:
        self._drag_cancel()
        row = self.tree.identify_row(event.y)
        if row and not self.locked and self.tree.identify_region(event.x, event.y) == "cell":
            self.drag, self.drag_y = int(row), event.y

    def _drag_move(self, event) -> None:
        if self.drag is None or (self.gap is None
                                 and abs(event.y - self.drag_y) < self.kit.px(6)):
            return
        rows = [(i, box) for i in range(len(self.steps)) if (box := self.tree.bbox(str(i)))]
        if not rows:
            return
        if event.y < rows[0][1][1]:
            self.tree.yview_scroll(-1, "units")
        elif event.y > self.tree.winfo_height() - self.kit.px(8):
            self.tree.yview_scroll(1, "units")
        index, (_x, y, _w, h) = min(rows, key=lambda r: abs(event.y - r[1][1] - r[1][3] / 2))
        below = event.y > y + h / 2
        self.gap = index + below
        self.drop_line.place(x=0, y=y + h * below - 1, relwidth=1)
        self.tree.config(cursor="fleur")

    def _drag_end(self, _event) -> None:
        start, gap = self.drag, self.gap
        self._drag_cancel()
        if start is None or gap is None or self.locked or drop_index(start, gap) == start:
            return
        if self.selection() != [start] or not self.flush():
            return
        steps = list(self.steps)
        target = drop_index(start, gap)
        steps.insert(target, steps.pop(start))
        self.commit(steps, target)
        self.say(f"Moved to step {target + 1}.")

    def _drag_cancel(self) -> None:
        self.drag = self.gap = None
        self.drop_line.place_forget()
        self.tree.config(cursor="")

    def show_all(self) -> None:
        if self.flush():
            self.say(self.host.show_steps(self.steps))

    def clear(self) -> None:
        if self.steps and self.host.confirm("Remove every step from this sequence?",
                                            parent=self.win):
            self.commit([])

    def show(self) -> None:
        index = self.selected()
        if index is not None and self.flush():
            step = self.steps[index]
            self.host.show_point(step.x, step.y)

    # Recording ------------------------------------------------------------

    def toggle_record(self) -> None:
        if self.recorder is None:
            self.start_recording()
        else:
            self.stop_recording()

    def start_recording(self) -> None:
        if not self.flush():
            return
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
        self.say("Recording clicks, drags and scrolling. Press Esc to finish.")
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

    def request_close(self) -> None:
        if self.flush() or self.host.confirm(
                f"Step {self.loaded[0] + 1} has an invalid value. Close without saving it?",
                parent=self.win):
            self.close()

    def close(self) -> None:
        self.stop_recording()
        self.flush()
        self.loaded = []
        self.win.destroy()
        self.host.editor_closed()
