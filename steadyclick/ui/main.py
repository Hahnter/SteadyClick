"""The main window. All widget work happens on the main thread.

The hotkey listener and the engine both report through `self.events`, which
`_drain` empties every 50 ms. Tk variables live for the whole session; the
widgets are rebuilt when the theme changes.
"""

from __future__ import annotations

import base64
from dataclasses import replace
import math
from pathlib import Path
import queue
import time
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, ttk

from .. import icon, winapi
from ..config import (APP, GUARD_MIN_INTERVAL_MS, Settings, Step, Store, check_field, clean_name,
                      active_advanced_options, reset_advanced_options, effective_min_interval_ms,
                      export_profile, has_speed, import_profile, import_warnings, load_store, read_json,
                      save_store, validate, without_warnings, write_json)
from ..engine import FINISHED, RELEASE_STOP, TIME_UP, USER_STOPS, Engine, State
from ..hotkeys import HotkeyListener, format_hotkey
from ..hold_trigger import HoldTrigger, MouseHoldListener
from ..summary import (duration, needs_spot, number as fmt_number, plural, run_text, section_texts,
                       unit)
from ..timing import cps_to_ms, ms_to_cps
from ..click_lock import ClickLock
from ..templates import TEMPLATES
from .dialogs import ask_text
from .mini import MiniView
from .overlays import Marker, Picker, RestRing, StepMarkers
from .sequence import SequenceEditor
from .theme import Kit, palette, style_ttk

BUTTON_LABELS = {"Left": "Left", "Right": "Right", "Middle": "Middle",
                 "Back": "Back (X1)", "Forward": "Forward (X2)"}
LABEL_BUTTONS = {v: k for k, v in BUTTON_LABELS.items()}
UNIT_LABELS = {"ms": "milliseconds", "s": "seconds", "min": "minutes", "cps": "per second"}
LABEL_UNITS = {v: k for k, v in UNIT_LABELS.items()}
UNIT_MS = {"ms": 1.0, "s": 1000.0, "min": 60_000.0}
PRESETS = (("Slow", 1000.0), ("Normal", 100.0), ("Fast", 50.0), ("Max", GUARD_MIN_INTERVAL_MS))
THEME_LABELS = {"system": "Match Windows", "light": "Light", "dark": "Dark"}
LABEL_THEMES = {v: k for k, v in THEME_LABELS.items()}
RANDOM_LABELS = {"plus_minus": "by up to", "range": "between"}
LABEL_RANDOMS = {v: k for k, v in RANDOM_LABELS.items()}
HOTKEY_ROWS = (("toggle_hotkey", "Start / Stop"), ("pause_hotkey", "Pause / Resume"),
               ("start_hotkey", "Start only"), ("stop_hotkey", "Stop only"),
               ("lock_hotkey", "Click lock"))
INT_FIELDS = ("variance_ms", "range_min_ms", "range_max_ms", "resume_after_s", "hold_ms",
              "burst_count", "burst_gap_ms", "start_delay_s",
              "repeat_count", "time_limit_s", "x", "y", "spread_px", "trigger_delay_ms",
              "rest_ms", "rest_px")
# Fields that are zero when off: a checkbox turns each one on, starting from this value.
OPTIONAL = {"repeat_count": 100, "time_limit_s": 60, "start_delay_s": 3, "resume_after_s": 3}
BOOL_FIELDS = ("randomize", "pause_on_move", "return_cursor", "spot_guard", "use_window", "focus_guard",
               "speed_guard",
               "corner_failsafe", "always_on_top", "show_advanced", "tray", "mini_view",
               "finish_alert")
FIELD_NAMES = {"variance_ms": "random variation", "hold_ms": "hold time",
               "range_min_ms": "shortest wait", "range_max_ms": "longest wait",
               "resume_after_s": "resume delay",
               "burst_count": "burst count", "burst_gap_ms": "burst gap",
               "start_delay_s": "start delay", "repeat_count": "limit",
               "time_limit_s": "time limit", "spread_px": "position variation", "x": "X", "y": "Y",
               "trigger_delay_ms": "hold delay", "rest_ms": "rest time",
               "rest_px": "movement allowed"}
BASIC_WIDTH, ADVANCED_WIDTH = 540, 540


def fmt_duration(seconds: float) -> str:
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def photo(size: int) -> tk.PhotoImage:
    return tk.PhotoImage(data=base64.b64encode(icon.png(size)).decode("ascii"), format="png")


class MainWindow:
    def __init__(self, root: tk.Tk, store: Store | None = None, save=save_store):
        self.root = root
        self.scale = root.winfo_fpixels("1i") / 96.0
        self.store = store or load_store(legacy_scale=winapi.system_scale())
        self._save = save
        s = replace(self.store.current(), show_advanced=False)
        for field, _title in HOTKEY_ROWS:
            setattr(self, field, getattr(s, field))
        self.random_mode = s.random_mode
        self.run_settings: Settings | None = None
        self.theme_pref = s.theme
        self.sequence: list[Step] = list(s.sequence)
        self.target = self._target_from(s)
        self.events: queue.SimpleQueue[tuple] = queue.SimpleQueue()
        self.run_id: int | None = None
        self.hold_trigger = HoldTrigger()
        self.hold_run_id: int | None = None
        self.capturing: str | None = None
        self.hotkey_window: tk.Toplevel | None = None
        self.editor: SequenceEditor | None = None
        self.picker: Picker | None = None
        self.marker: Marker | StepMarkers | None = None
        self.mini: MiniView | None = None
        self.mini_pos: tuple[int, int] | None = None  # where the user last left it
        self.mini_pending = False  # switch once the cursor has left the main window
        self.status = ("●  Ready", "accent")
        self.paused = False
        self.tray_on = False
        self.details_visible = False
        self.locked_widgets = {}
        self.open_cards = {"Speed"}  # Advanced sections currently expanded
        self.shown_interval: tuple[str, str, float] | None = None
        self.windows = winapi.WindowFinder()
        self.engine = Engine(lambda kind, run, data: self.events.put(("engine", kind, run, data)))
        self.click_lock = ClickLock(self.engine._mouse)
        self.rest_ring: RestRing | None = None
        self.profile_var = tk.StringVar()  # the checked item in profile menus

        self.vars: dict[str, tk.Variable] = {}
        for name in ("interval", *INT_FIELDS, "speed_unit", "click_type", "position"):
            self.vars[name] = tk.StringVar()
        for name in BOOL_FIELDS:
            self.vars[name] = tk.BooleanVar()
        self.optional_on = {name: tk.BooleanVar() for name in OPTIONAL}
        self.vars["interval"].trace_add("write", lambda *_: self._update_speed_hint())
        self.field_check = None
        for name in ("interval", *INT_FIELDS):
            self.vars[name].trace_add("write", lambda *_: self._check_fields_soon())

        self.icons = [photo(size) for size in (16, 32, 48)]
        root.iconphoto(True, *self.icons)
        root.title(APP)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Unmap>", self._on_unmap)
        self._build()
        self._load(s)
        self._sync_tray()
        self.listener = HotkeyListener(lambda combo: self.events.put(("combo", combo)))
        self.listener.start()
        self.mouse_listener = MouseHoldListener(
            lambda *event: self.events.put(("mouse_hold", *event)))
        self.mouse_listener.start()
        root.after(50, self._drain)
        root.after(3000, self._watch_system_theme)

    # Building -----------------------------------------------------------

    def _build(self):
        self.c = palette(self.theme_pref)
        self.kit = kit = Kit(self.root, self.c, self.scale)
        style_ttk(self.root, self.c, self.scale)
        self.root.configure(bg=self.c["bg"])
        self.shell = self._build_shell(kit)
        kit.title_bar(self.root)

    def _rebuild(self):
        """Recreate every widget, e.g. after a theme change. Variables keep their values."""
        reopen_editor = self.editor is not None
        self._close_hotkeys()
        if self.editor:
            self.editor.close()
        mini, self.mini = self.mini, None
        if mini:
            mini.close()
        self.preferences_window.destroy()
        self.shell.destroy()
        self._build()
        self._refresh_widgets()
        self._fit_window()
        if reopen_editor:
            self.open_editor()
        if mini:
            self.mini = MiniView(self)

    def _build_shell(self, kit: Kit):
        c, v, px = self.c, self.vars, kit.px
        shell = tk.Frame(self.root, bg=c["bg"])
        shell.pack(fill="both", expand=True, padx=px(22), pady=px(12))

        top = tk.Frame(shell, bg=c["bg"])
        top.pack(fill="x")
        kit.label(top, APP, 19, bold=True, bg=c["bg"]).pack(side="left")
        kit.small_button(top, "Settings", self._open_settings).pack(side="right")
        self.profile_bar = tk.Frame(top, bg=c["bg"])
        self.profile_bar.pack(side="right", padx=px((0, 6)))
        self.profile_box = kit.combo(self.profile_bar, (), 14, self._profile_selected)
        self.profile_box.pack(side="left")
        kit.tip(self.profile_box, "Each profile saves its own setup.")
        self.profile_new_btn = kit.small_button(self.profile_bar, "+ New", self._new_menu)
        self.profile_new_btn.pack(side="left", padx=px((6, 0)))
        self.profile_menu_btn = kit.small_button(self.profile_bar, "•••", self._profile_menu)
        self.profile_menu_btn.pack(side="left", padx=px((4, 0)))
        kit.tip(self.profile_menu_btn, "Duplicate, rename, delete, reset, import or export this profile")

        strip = tk.Frame(shell, bg=c["strip"], highlightbackground=c["strip_border"],
                         highlightthickness=1)
        strip.pack(fill="x", pady=px((8, 8)))
        inner = tk.Frame(strip, bg=c["strip"])
        inner.pack(fill="x", padx=px(16), pady=px(7))
        line = tk.Frame(inner, bg=c["strip"])
        line.pack(fill="x")
        self.status_label = kit.label(line, self.status[0], color=c[self.status[1]], bold=True, bg=c["strip"])
        self.status_label.pack(side="left")
        self.details_btn = kit.link(line, "Hide details" if self.details_visible else
                                    "Show details", self._toggle_details, bg=c["strip"])
        self.details_btn.pack(side="right", padx=px((12, 0)))
        self.count_label = kit.label(line, "0 clicks", bold=True, bg=c["strip"])
        self.count_label.pack(side="right")
        self.stats_label = kit.label(inner, "", 9, c["muted"], bg=c["strip"])
        self.advanced_notice = tk.Frame(shell, bg=c["strip"])
        self.advanced_notice.pack(fill="x", pady=px((0, 8)))
        self.advanced_summary = kit.label(self.advanced_notice, "", 9, c["warn"], bg=c["strip"])
        notice_buttons = tk.Frame(self.advanced_notice, bg=c["strip"])
        notice_buttons.pack(side="right", padx=px((6, 10)), pady=px(5))
        self.advanced_summary.pack(side="left", padx=px((10, 0)))
        self.review_advanced_btn = kit.small_button(notice_buttons, "Review", lambda: self._select_tab(True))
        self.review_advanced_btn.pack(side="left")
        self.reset_advanced_btn = kit.small_button(notice_buttons, "Reset", self._reset_advanced)
        self.reset_advanced_btn.pack(side="left", padx=px((6, 0)))
        kit.tip(self.review_advanced_btn, "Open Advanced to see these options")
        kit.tip(self.reset_advanced_btn, "Turn these options off and restore the safety defaults. "
                                         "Saved steps are kept.")

        self.tabs = ttk.Notebook(shell)
        self.tab_pages = [tk.Frame(self.tabs, bg=c["bg"]) for _ in range(2)]
        for page, name in zip(self.tab_pages, ("Basic", "Advanced")):
            self.tabs.add(page, text=name)
        self.tabs.pack(fill="both", expand=True)
        self.mini_btn = kit.link(shell, "Mini view", self.enter_mini)
        self.mini_btn.place(in_=self.tabs, relx=1.0, y=px(8), anchor="ne")
        kit.tip(self.mini_btn, "Shrink to a small bar that stays on top. To do this on every "
                               "run, see Settings.")
        self.tabs.bind("<<NotebookTabChanged>>", self._tab_changed)
        self.scroll_area = scroll_area = tk.Frame(self.tabs, bg=c["bg"])
        scroll_area.pack(in_=self.tab_pages[0], fill="both", expand=True)
        scroll_area.lift(self.tab_pages[0])
        self.body_canvas = canvas = tk.Canvas(scroll_area, bg=c["bg"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(scroll_area, orient="vertical", command=canvas.yview)

        def scrolled(first, last):
            scrollbar.set(first, last)
            if float(first) <= 0 and float(last) >= 1:
                scrollbar.pack_forget()
            elif not scrollbar.winfo_manager():
                scrollbar.pack(side="right", fill="y", before=canvas)

        self.scrollbar = scrollbar
        canvas.configure(yscrollcommand=scrolled)
        canvas.pack(side="left", fill="both", expand=True)
        body = self.run_controls = tk.Frame(canvas, bg=c["bg"])
        body_id = canvas.create_window((0, 0), window=body, anchor="nw")
        body.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(body_id, width=e.width))
        self.root.bind("<MouseWheel>", self._scroll_body)

        self.columns = [tk.Frame(body, bg=c["bg"]) for _ in range(2)]
        save = self._save_if_valid

        speed_card, speed = kit.card(body, "Speed")
        self.preset_row = kit.row(speed, (0, 8))
        kit.field_label(self.preset_row, "Preset")
        self.preset_buttons = []
        for title, ms in PRESETS:
            button = kit.small_button(self.preset_row, f"{title} {ms_to_cps(ms):g}/s",
                                      lambda ms=ms: self._preset(ms))
            button.pack(side="left", padx=px((0, 6)))
            self.preset_buttons.append((button, ms))
        self.speed_note = kit.muted(speed)
        r = self.base_speed_row = kit.row(speed)
        self.speed_label = kit.field_label(r, "Click every")
        self.interval_entry = kit.entry(r, v["interval"], 9, save)
        self.interval_entry.pack(side="left")
        self.unit_box = kit.combo(r, UNIT_LABELS.values(), 12, self._unit_changed)
        self.unit_box.pack(side="left", padx=px((6, 0)))
        self.speed_hint = kit.label(r, "", color=c["accent"], bold=True)
        self.speed_hint.pack(side="left", padx=px((14, 0)))
        r = self.random_row = kit.row(speed, (10, 0))
        randomize = kit.check(r, "Randomize", v["randomize"], self._random_changed)
        randomize.pack(side="left")
        kit.tip(randomize, "Vary the wait so clicks aren't perfectly even.")
        self.random_box = kit.combo(r, RANDOM_LABELS.values(), 10, self._random_changed)
        self.random_box.pack(side="left", padx=px((6, 6)))
        self.variance_frame = kit.frame(r)
        kit.entry(self.variance_frame, v["variance_ms"], 6, save).pack(side="left")
        kit.muted(self.variance_frame, "ms").pack(side="left", padx=px((5, 0)))
        self.range_frame = kit.frame(r)
        kit.entry(self.range_frame, v["range_min_ms"], 6, self._range_edited).pack(side="left")
        kit.muted(self.range_frame, "and").pack(side="left", padx=px(5))
        kit.entry(self.range_frame, v["range_max_ms"], 6, self._range_edited).pack(side="left")
        kit.muted(self.range_frame, "ms").pack(side="left", padx=px((5, 0)))

        click_card, click = kit.card(body, "Click")
        r = kit.row(click)
        kit.field_label(r, "Button")
        self.button_box = kit.combo(r, BUTTON_LABELS.values(), 12, save)
        self.button_box.pack(side="left")
        r = kit.row(click, (8, 0))
        kit.field_label(r, "Type")
        self.type_radios = [kit.radio(r, title, v["click_type"], value, self._type_changed)
                            for title, value in (("Single", "single"), ("Double", "double"),
                                                 ("Triple", "triple"), ("Hold", "hold"))]
        for radio in self.type_radios:
            radio.pack(side="left")
        self.hold_entry = kit.entry(r, v["hold_ms"], 6, save)
        self.hold_entry.pack(side="left", padx=px((8, 4)))
        self.hold_unit = kit.muted(r, "ms")
        self.hold_unit.pack(side="left")
        self.basic_repeat_row = kit.frame(click)
        kit.field_label(self.basic_repeat_row, "Limit")
        self.optional_entries = {name: [] for name in OPTIONAL}
        self.repeat_units = [self._optional(self.basic_repeat_row, "repeat_count", "Stop after", "")]
        self.burst_row = kit.frame(click)
        kit.field_label(self.burst_row, "Burst", "Click this many times in a row. "
                        "1 means no burst.")
        self.burst_entry = kit.entry(self.burst_row, v["burst_count"], 4, save)
        self.burst_entry.pack(side="left")
        kit.muted(self.burst_row, "clicks,").pack(side="left", padx=px((5, 7)))
        self.burst_gap_entry = kit.entry(self.burst_row, v["burst_gap_ms"], 5, save)
        self.burst_gap_entry.pack(side="left")
        kit.muted(self.burst_row, "ms apart").pack(side="left", padx=px((5, 0)))
        self.click_note = kit.muted(click, "Each step sets its own click.")
        r = self.trigger_row = kit.row(click, (8, 0))
        kit.field_label(r, "Start on hold", "Start by holding this mouse button outside "
                        "SteadyClick. Release it to stop.")
        self.trigger_box = kit.combo(r, ("Off", "Left", "Right"), 7, self._hold_changed)
        self.trigger_box.pack(side="left")
        kit.muted(r, "after").pack(side="left", padx=px(7))
        kit.entry(r, v["trigger_delay_ms"], 6, self._hold_changed).pack(side="left")
        kit.muted(r, "ms").pack(side="left", padx=px((5, 0)))
        self.trigger_note = kit.muted(click, "Hold to start. Release to stop.")
        self.trigger_note.config(anchor="w")

        limits_card, limits = kit.card(body, "Run limits")
        self.start_delay_row = kit.frame(limits)
        self._optional(self.start_delay_row, "start_delay_s", "Wait", "seconds before starting", 9)
        r = self.repeat_row = kit.row(limits)
        self.repeat_units.append(self._optional(r, "repeat_count", "Stop after", "", 9))
        self.time_row = kit.frame(limits)
        self._optional(self.time_row, "time_limit_s", "Stop after", "seconds", 9,
                       "Leaves out the start delay, pauses and time spent waiting for a window.")

        position_card, position = kit.card(body, "Position")
        r = kit.row(position, (0, 6))
        self.position_radios = []
        for title, value in (("Follow mouse", "Cursor"), ("Fixed spot", "Fixed"),
                             ("Sequence", "Sequence"), ("Rest to click", "Rest")):
            radio = kit.radio(r, title, v["position"], value, self._position_changed)
            radio.pack(side="left", padx=px((0, 10)))
            self.position_radios.append(radio)
        self.several_btn = kit.link(r, "Click several spots…", self._several_spots, bg=c["card"])
        kit.tip(self.several_btn, "Build a sequence: a list of spots to click in order")
        self.xy_row = kit.frame(position)
        kit.field_label(self.xy_row, "Spot (X, Y)")
        self.x_entry = kit.entry(self.xy_row, v["x"], 6, save)
        self.x_entry.pack(side="left")
        self.y_entry = kit.entry(self.xy_row, v["y"], 6, save)
        self.y_entry.pack(side="left", padx=px((6, 0)))
        self.pick_btn = kit.small_button(self.xy_row, "Pick spot", self._pick_fixed)
        self.pick_btn.pack(side="left", padx=px((15, 5)))
        self.show_btn = kit.small_button(self.xy_row, "Show spot", self._show_fixed)
        self.show_btn.pack(side="left")
        self.seq_row = kit.frame(position)
        self.seq_label = kit.label(self.seq_row, "")
        self.seq_label.pack(side="left")
        kit.small_button(self.seq_row, "Edit sequence", self.open_editor).pack(
            side="left", padx=px((12, 0)))
        self.rest_rows = kit.frame(position)
        r = kit.row(self.rest_rows)
        kit.field_label(r, "Click after", "How long to keep the mouse still before it clicks.")
        kit.entry(r, v["rest_ms"], 6, save).pack(side="left")
        kit.muted(r, "ms of rest").pack(side="left", padx=px((5, 0)))
        r = kit.row(self.rest_rows, (8, 0))
        kit.field_label(r, "Ignore", "Smaller movements still count as resting. Raise this if "
                        "it's hard to keep the mouse still.")
        kit.entry(r, v["rest_px"], 6, save).pack(side="left")
        kit.muted(r, "px of movement").pack(side="left", padx=px((5, 0)))
        kit.muted(self.rest_rows, "Move the mouse to click again. A ring shows the time left.").pack(
            anchor="w", pady=px((6, 0)))
        self.extras_row = kit.frame(position)
        kit.field_label(self.extras_row, "Variation ±", "Click at random, up to this many pixels "
                        "from the spot.")
        self.spread_entry = kit.entry(self.extras_row, v["spread_px"], 4, save)
        self.spread_entry.pack(side="left", padx=px((0, 5)))
        kit.muted(self.extras_row, "px").pack(side="left")
        self.guard_row = kit.frame(position)
        self.guard_check = kit.check(self.guard_row, "Stop if the spot changes", v["spot_guard"],
                                     save)
        self.guard_check.pack(side="left")
        kit.tip(self.guard_check, "Remembers how each spot looks the first time, and stops if it "
                "looks different later. For example, when a message covers the button.")
        self.return_check = kit.check(self.extras_row, "Return the cursor afterward",
                                      v["return_cursor"], save)
        self.return_check.pack(side="left", padx=px((16, 0)))
        self.window_rows = kit.frame(position)
        r = kit.row(self.window_rows)
        target = kit.check(r, "Target window", v["use_window"], self._use_window_changed)
        target.pack(side="left")
        kit.tip(target, "Click only inside one program's window. Spots move with it.")
        self.window_label = kit.label(r, "", bold=True)
        self.window_label.pack(side="left", padx=px((2, 0)))
        kit.small_button(r, "Choose window", self._choose_window).pack(side="right")
        r = kit.row(self.window_rows, (4, 0))
        self.focus_check = kit.check(r, "Wait until this window is active", v["focus_guard"],
                                     save)
        self.focus_check.pack(side="left", padx=px((22, 0)))

        safety_card, safety = kit.card(body, "Safety")
        kit.muted(safety, "For all profiles").pack(anchor="w")
        corners = kit.check(safety, "Stop at screen corners", v["corner_failsafe"], save)
        corners.pack(anchor="w")
        kit.tip(corners, "Push the mouse into any corner of the screen to stop right away.")
        kit.check(safety, "Pause when I move the mouse",
                  v["pause_on_move"], self._move_pause_changed).pack(anchor="w", pady=px((4, 0)))
        r = kit.row(safety, (4, 0))
        kit.frame(r, width=px(18)).pack(side="left")
        self._optional(r, "resume_after_s", "Resume after", "seconds without movement")
        kit.muted(safety, "For this profile").pack(anchor="w", pady=px((10, 0)))
        kit.check(safety, f"Cap speed at {ms_to_cps(GUARD_MIN_INTERVAL_MS):g} clicks per second",
                  v["speed_guard"], self._guard_changed).pack(anchor="w")

        self.preferences_window = preferences = kit.toplevel(self.root, "Settings")
        preferences.withdraw()
        preferences.protocol("WM_DELETE_WINDOW", preferences.withdraw)
        app_card, app = kit.card(preferences, "Settings")
        app_card.pack(fill="both", expand=True, padx=px(12), pady=px(12))
        self.hotkey_btn = kit.small_button(app, "Hotkeys", self._open_hotkeys, bold=True)
        self.hotkey_btn.pack(anchor="w", pady=px((0, 8)))
        kit.check(app, "Always on top", v["always_on_top"], self._topmost_changed).pack(anchor="w")
        kit.check(app, "Switch to the mini view while running", v["mini_view"], save).pack(
            anchor="w")
        alert = kit.check(app, "Alert me when a run ends", v["finish_alert"], save)
        alert.pack(anchor="w", pady=px((0, 6)))
        kit.tip(alert, "Plays a sound when a run ends by itself. Also shows a notification "
                       "if Minimize to tray is on.")
        r = kit.row(app)
        kit.muted(r, "Theme").pack(side="left", padx=px((0, 7)))
        self.theme_box = kit.combo(r, THEME_LABELS.values(), 15, self._theme_changed)
        self.theme_box.pack(side="left")
        tray = kit.check(app, "Minimize to tray", v["tray"], self._tray_changed)
        tray.pack(anchor="w", pady=px((6, 0)))
        if not self._tray_supported():
            tray.config(state="disabled", text="Minimize to tray (not available in this Python build)")

        self.basic_cards = (speed_card, click_card, position_card)
        self.layout_left = (speed_card, click_card, limits_card, safety_card)
        self.layout_right = (position_card,)
        self.cards = (*self.layout_left, position_card)
        for card in self.cards:
            kit.make_collapsible(card, self._toggle_card)

        self._collect_entries()

        footer = tk.Frame(shell, bg=c["bg"])
        footer.pack(fill="x", pady=px((5, 7)))
        kit.label(footer, "Esc to stop", 9, c["muted"], bg=c["bg"]).pack(side="right", anchor="n")

        self.run_summary = kit.label(footer, "", 10, bg=c["bg"], justify="left",
                                     wraplength=px(405))
        self.run_summary.pack(side="left")

        buttons = tk.Frame(shell, bg=c["bg"])
        buttons.pack(fill="x")
        self.pause_btn = tk.Button(buttons, command=self.engine.toggle_pause, bg=c["pale"],
                                   fg=c["accent"], activebackground=c["pale_active"],
                                   activeforeground=c["accent"], disabledforeground=c["disabled"],
                                   relief="flat", bd=0, cursor="hand2",
                                   font=("Segoe UI", 11, "bold"), pady=px(10), width=12)
        self.pause_btn.pack(side="right", padx=px((8, 0)))
        self.start_btn = tk.Button(buttons, command=self.toggle, fg=c["on_button"],
                                   activeforeground=c["on_button"], relief="flat", bd=0,
                                   cursor="hand2", font=("Segoe UI", 11, "bold"), pady=px(10))
        self.start_btn.pack(side="left", fill="x", expand=True)
        return shell

    def _optional(self, parent, name, text, suffix, width=0, tip=""):
        """A checkbox that turns a field on, e.g. "[x] Stop after [100] clicks"."""
        kit = self.kit
        check = kit.check(parent, text, self.optional_on[name], lambda: self._optional_changed(name))
        check.config(width=width, anchor="w")
        check.pack(side="left")
        entry = kit.entry(parent, self.vars[name], 6, self._save_if_valid)
        entry.pack(side="left", padx=kit.px(6))
        self.optional_entries[name].append((check, entry))
        label = kit.muted(parent, suffix)
        label.pack(side="left")
        if tip:
            kit.tip(check, tip)
        return label

    def _optional_changed(self, name):
        self._refresh_optional()
        if self.optional_on[name].get():
            for _check, entry in self.optional_entries[name]:
                if entry.winfo_ismapped():
                    entry.focus_set()
                    entry.selection_range(0, "end")
        self._save_if_valid()

    def _refresh_optional(self):
        """Enable each optional field's entry only while its checkbox is on."""
        moving = self.vars["pause_on_move"].get()
        for name, places in self.optional_entries.items():
            usable = name != "resume_after_s" or moving
            for check, entry in places:
                check.config(state="normal" if usable else "disabled")
                entry.config(state="normal" if usable and self.optional_on[name].get()
                             else "disabled")

    def _fit_window(self):
        self.root.update_idletasks()
        width = self.kit.px(ADVANCED_WIDTH if self.vars["show_advanced"].get() else BASIC_WIDTH)
        left, top, right, bottom = winapi.work_area(self.root.winfo_rootx(), self.root.winfo_rooty())
        # Swap the tab page's requested height for the height the controls need.
        page = max(p.winfo_reqheight() for p in self.tab_pages)
        height = (self.shell.winfo_reqheight() + self.kit.px(24 + 4) - page
                  + self.run_controls.winfo_reqheight())
        height = min(height, bottom - top - self.kit.px(100))
        if self.vars["show_advanced"].get():
            height = min(max(height, self.kit.px(600)), self.kit.px(780),
                         bottom - top - self.kit.px(100))
        self.root.minsize(width - self.kit.px(20), min(height, self.kit.px(600)))
        y = self.root.winfo_y()
        if y + height > bottom - self.kit.px(80):  # keep the buttons above the taskbar
            self.root.geometry(f"{width}x{height}+{self.root.winfo_x()}"
                               f"+{max(top, bottom - self.kit.px(80) - height)}")
        else:
            self.root.geometry(f"{width}x{height}")

    def _open_settings(self):
        self.preferences_window.deiconify()
        self.preferences_window.lift()

    def _scroll_body(self, event):
        if event.widget.winfo_toplevel() == self.root and self.scrollbar.winfo_manager():
            self.body_canvas.yview_scroll(-int(event.delta / 120), "units")

    def _toggle_details(self):
        self.details_visible = not self.details_visible
        self.details_btn.config(text="Hide details" if self.details_visible else "Show details")
        if self.details_visible and self.stats_label.cget("text"):
            self.stats_label.pack(anchor="w", pady=self.kit.px((3, 0)))
        else:
            self.stats_label.pack_forget()

    def _lock_controls(self, locked):
        if locked:
            if self.locked_widgets:
                return
            def visit(parent):
                for widget in parent.winfo_children():
                    if isinstance(widget, (tk.Entry, tk.Button, tk.Checkbutton,
                                           tk.Radiobutton, ttk.Combobox)):
                        self.locked_widgets[widget] = widget.cget("state")
                        widget.configure(state="disabled")
                    visit(widget)
            visit(self.run_controls)
            visit(self.preferences_window)
            for card in self.cards:  # looking inside a section is always fine
                self.locked_widgets.pop(card.toggle, None)
                card.toggle.config(state="normal")
            self.profile_new_btn.config(state="disabled")
            self.profile_menu_btn.config(state="disabled")
            self.tabs.tab(0 if self.vars["show_advanced"].get() else 1, state="disabled")
            self.review_advanced_btn.config(state="disabled")
            self.reset_advanced_btn.config(state="disabled")
        else:
            for widget, state in self.locked_widgets.items():
                if widget.winfo_exists():
                    widget.configure(state=state)
            self.locked_widgets.clear()
            self.profile_new_btn.config(state="normal")
            self.profile_menu_btn.config(state="normal")
            for page in self.tab_pages:
                self.tabs.tab(page, state="normal")
            self.review_advanced_btn.config(state="normal")
            self.reset_advanced_btn.config(state="normal")

    # Settings <-> widgets -----------------------------------------------

    @staticmethod
    def _target_from(s: Settings) -> dict | None:
        if not s.window_exe:
            return None
        return {"exe": s.window_exe, "cls": s.window_cls, "title": s.window_title}

    def _load(self, s: Settings):
        """Show a full Settings object in the widgets."""
        v = self.vars
        v["speed_unit"].set(s.speed_unit)
        self._show_interval(s.interval_ms)
        for name in INT_FIELDS:
            value = getattr(s, name)
            if name in OPTIONAL:
                self.optional_on[name].set(bool(value))
                value = value or OPTIONAL[name]
            v[name].set(str(value))
        for name in ("click_type", "position", *BOOL_FIELDS):
            v[name].set(getattr(s, name))
        self.button_choice = s.button
        self.hold_trigger.cancel()
        self.trigger_choice = s.trigger_button
        self._configure_hold(s.trigger_button, s.trigger_delay_ms)
        self.random_mode = s.random_mode
        self.sequence = list(s.sequence)
        self.target = self._target_from(s)
        self.root.attributes("-topmost", s.always_on_top)
        self._refresh_widgets()
        self._fit_window()
        if self.editor:
            self.editor.refresh(select=0)

    def _refresh_widgets(self):
        """Bring widget states in line with the variables."""
        self.button_box.set(BUTTON_LABELS[getattr(self, "button_choice", "Left")])
        self.trigger_box.set(self.trigger_choice)
        self.unit_box.set(UNIT_LABELS[self.vars["speed_unit"].get()])
        self.theme_box.set(THEME_LABELS[self.theme_pref])
        self.random_box.set(RANDOM_LABELS[self.random_mode])
        self._random_changed(save=False)
        self._move_pause_changed(save=False)
        self._refresh_profiles()
        self._layout(self.vars["show_advanced"].get())
        self._type_changed(save=False)
        self._position_changed(save=False)
        self._update_speed_hint()
        self._set_idle_labels() if self.run_id is None else self._set_running_labels()

    @staticmethod
    def _interval_text(ms: float, unit: str) -> str:
        value = ms_to_cps(ms) if unit == "cps" else ms / UNIT_MS[unit]
        if unit == "ms":
            return fmt_number(value, 2)
        return fmt_number(value, max(3, 2 - math.floor(math.log10(value))))

    def _show_interval(self, ms: float):
        """Fill in the speed. The exact value is kept, since the text may be rounded."""
        unit = self.vars["speed_unit"].get()
        text = self._interval_text(ms, unit)
        self.shown_interval = (text, unit, ms)
        self.vars["interval"].set(text)

    def _interval_ms(self) -> float:
        text = self.vars["interval"].get().strip().replace(",", "")
        unit = self.vars["speed_unit"].get()
        if self.shown_interval and self.shown_interval[:2] == (text, unit):
            return self.shown_interval[2]
        try:
            value = float(text)
        except ValueError:
            raise ValueError("Enter a number for the speed.") from None
        if not value > 0 or value != value or value == float("inf"):
            raise ValueError("The speed must be above zero.")
        return cps_to_ms(value) if unit == "cps" else value * UNIT_MS[unit]

    def _settings(self) -> Settings:
        v = self.vars
        values = {}
        saved = self.store.current()
        for name in INT_FIELDS:
            if name in OPTIONAL and not self.optional_on[name].get():
                values[name] = 0
                continue
            try:
                values[name] = self._int_value(name)
            except ValueError:
                if self._field_applies(name):
                    raise
                # A bad value in a field this mode doesn't use mustn't block the run.
                values[name] = getattr(saved, name)
        if (values["range_min_ms"] > values["range_max_ms"]
                and not self._field_applies("range_min_ms")):
            values.update(range_min_ms=saved.range_min_ms, range_max_ms=saved.range_max_ms)
        try:
            interval_ms = self._interval_ms()
            check_field("interval_ms", interval_ms)
        except ValueError:
            if self._field_applies("interval"):
                raise
            interval_ms = saved.interval_ms
        self.button_choice = LABEL_BUTTONS.get(self.button_box.get(), "Left")
        target = self.target or {"exe": "", "cls": "", "title": ""}
        s = Settings(
            interval_ms=interval_ms, speed_unit=v["speed_unit"].get(),
            button=self.button_choice, click_type=v["click_type"].get(),
            position=v["position"].get(), sequence=tuple(self.sequence),
            window_exe=target["exe"], window_cls=target["cls"], window_title=target["title"],
            random_mode=self.random_mode,
            trigger_button=self.trigger_box.get(),
            **{field: getattr(self, field) for field, _title in HOTKEY_ROWS},
            theme=self.theme_pref, **{name: bool(v[name].get()) for name in BOOL_FIELDS},
            **values)
        validate(s)
        return s

    def _save_if_valid(self):
        try:
            s = self._settings()
            self._configure_hold(s.trigger_button, s.trigger_delay_ms)
            self.store.update(s)
            self._save(self.store)
        except (ValueError, OSError):
            pass  # The field itself shows what's wrong, and Start explains it.
        self._update_advanced_notice()
        self._check_fields()

    # Field problems -----------------------------------------------------

    def _collect_entries(self):
        """Map each field to its entries and the card row each one sits in."""
        self.field_entries: dict[str, list] = {}
        self.error_labels: dict[tk.Misc, tk.Label] = {}
        names = {str(self.vars[name]): name for name in ("interval", *INT_FIELDS)}

        def visit(parent, row):
            for widget in parent.winfo_children():
                if isinstance(widget, tk.Entry) and not isinstance(widget, ttk.Entry):
                    name = names[str(widget.cget("textvariable"))]
                    self.field_entries.setdefault(name, []).append((widget, row))
                elif isinstance(widget, tk.Frame):
                    visit(widget, row or widget)

        for card in self.cards:
            visit(card.content, None)
            for row in card.content.winfo_children():
                if isinstance(row, tk.Frame):
                    row.card = card

    def _field_applies(self, name) -> bool:
        """Whether the current mode uses this field at all."""
        position = self.vars["position"].get()
        sequence = position == "Sequence"
        rest = position == "Rest"
        ranged = self.random_mode == "range" and not sequence and not rest
        if name in ("rest_ms", "rest_px"):
            return rest
        if name in ("x", "y"):
            return position == "Fixed"
        if name == "spread_px":
            return position in ("Fixed", "Sequence")
        if name in ("burst_count", "burst_gap_ms"):
            return not sequence
        if name == "hold_ms":
            return self.vars["click_type"].get() == "hold" and not sequence
        if name in OPTIONAL and not self.optional_on[name].get():
            return False
        if name == "resume_after_s":
            return self.vars["pause_on_move"].get()
        if name in ("range_min_ms", "range_max_ms"):
            return ranged
        if name == "variance_ms":
            return not ranged and not rest
        if name == "interval":
            return not sequence and not rest and not (ranged and self.vars["randomize"].get())
        return True

    def _int_value(self, name) -> int:
        try:
            value = int(self.vars[name].get().strip().replace(",", ""))
        except ValueError:
            raise ValueError(f"Enter a whole number for the {FIELD_NAMES[name]}.") from None
        check_field(name, value)
        if name in OPTIONAL and not value:
            raise ValueError(f"The {FIELD_NAMES[name]} must be at least 1.")
        return value

    def _field_problem(self, name) -> str | None:
        if not self._field_applies(name):
            return None
        capped = self.vars["speed_guard"].get()
        cap = (f"The cap is {ms_to_cps(GUARD_MIN_INTERVAL_MS):g} clicks per second. "
               "Slow down, or turn it off in Advanced > Safety.")
        try:
            if name == "interval":
                ms = self._interval_ms()
                check_field("interval_ms", ms)
                return cap if capped and ms < GUARD_MIN_INTERVAL_MS else None
            value = self._int_value(name)
        except ValueError as exc:
            return str(exc)
        if (name == "range_min_ms" and capped and self.vars["randomize"].get()
                and value < GUARD_MIN_INTERVAL_MS):
            return cap
        if name == "range_max_ms":
            try:
                if value < self._int_value("range_min_ms"):
                    return "The longest wait can't be shorter than the shortest wait."
            except ValueError:
                pass  # reported on the other field
        return None

    def _check_fields_soon(self):
        """Wait for a pause in typing, so a half-typed number isn't flagged."""
        if self.field_check is not None:
            self.root.after_cancel(self.field_check)
        self.field_check = self.root.after(500, self._check_fields)

    def _check_fields(self):
        """Mark every invalid field and explain it below its row."""
        if self.field_check is not None:
            self.root.after_cancel(self.field_check)
            self.field_check = None
        messages, broken = {}, set()
        for name, places in self.field_entries.items():
            problem = self._field_problem(name)
            if problem:
                broken.update(row.card for _widget, row in places)
            for widget, row in places:
                self.kit.mark_entry(widget, problem is not None)
                if problem and row.winfo_manager():
                    messages.setdefault(row, problem)
        for row, label in self.error_labels.items():
            if row not in messages:
                label.pack_forget()
        for row, text in messages.items():
            label = self.error_labels.get(row)
            if label is None:
                label = self.error_labels[row] = self.kit.label(
                    row.master, "", 9, self.c["danger"], justify="left",
                    wraplength=self.kit.px(430))
            label.config(text=text)
            label.pack(anchor="w", pady=self.kit.px((3, 0)), after=row)
        self._describe(broken)
        self._grow_to_fit()

    def _describe(self, broken):
        """Refresh the sentence above Start, the section summaries and the presets."""
        c = self.c
        try:
            s = self._settings()
        except ValueError:
            s = self.store.current()
        if broken:
            hidden = not any(widget.winfo_manager() and row.winfo_manager()
                             for name, places in self.field_entries.items()
                             if self._field_problem(name) for widget, row in places)
            self.run_summary.config(fg=c["danger"], text=(
                "Fix the invalid value in Advanced to start." if hidden
                else "Fix the value in red to start."))
        else:
            self.run_summary.config(text=run_text(s), fg=c["ink"])
        for label in self.repeat_units:
            label.config(text=unit(s) + "s" * (s.repeat_count != 1))
        texts = section_texts(s)
        for card in self.cards:
            bad = card in broken
            card.summary.config(text="Needs fixing" if bad else
                                "" if card.name in self.open_cards else texts[card.name],
                                fg=c["danger"] if bad else c["muted"])
        try:
            current = self._interval_ms() if self._field_applies("interval") else None
        except ValueError:
            current = None
        for button, ms in self.preset_buttons:
            chosen = current is not None and abs(current - ms) < 0.005
            button.config(bg=c["button"] if chosen else c["pale"],
                          fg=c["on_button"] if chosen else c["accent"],
                          activebackground=c["button_active"] if chosen else c["pale_active"],
                          activeforeground=c["on_button"] if chosen else c["accent"])

    def _toggle_card(self, card):
        self.open_cards ^= {card.name}
        opened = card.name in self.open_cards
        self.kit.set_card(card, True, opened)
        self._check_fields()
        self.root.update_idletasks()
        if self.run_controls.winfo_reqheight() > self.body_canvas.winfo_height():
            self._fit_window()
            self.root.update_idletasks()
        if opened:
            self._scroll_to(card)

    def _grow_to_fit(self):
        """Basic never needs scrolling, so make room when it gains a row."""
        self.root.update_idletasks()
        if (not self.vars["show_advanced"].get() and self.body_canvas.winfo_ismapped()
                and self.run_controls.winfo_reqheight() > self.body_canvas.winfo_height()):
            self._fit_window()

    def _focus_problem(self):
        """Take the user to the first invalid field, opening Advanced if it's there."""
        for name, places in self.field_entries.items():
            if self._field_problem(name) is None:
                continue
            if not any(widget.winfo_ismapped() for widget, _row in places):
                self._select_tab(True)
                self.root.update_idletasks()
            if self.vars["show_advanced"].get():
                for card in {row.card for _widget, row in places}:
                    if card.name not in self.open_cards:
                        self._toggle_card(card)
                self.root.update()
            for widget, row in places:
                if row.winfo_manager() and widget.winfo_ismapped():
                    widget.focus_set()
                    widget.selection_range(0, "end")
                    self._scroll_to(widget)
                    return

    def _scroll_to(self, widget):
        top = widget.winfo_rooty() - self.run_controls.winfo_rooty()
        first, last = (part * self.run_controls.winfo_height() for part in self.body_canvas.yview())
        if top < first or top + widget.winfo_height() > last:
            gap = 0 if widget in self.cards else self.kit.px(40)
            self.body_canvas.yview_moveto(max(0, top - gap)
                                          / self.run_controls.winfo_height())

    # Reactions ----------------------------------------------------------

    def _configure_hold(self, button, delay_ms):
        if self.hold_trigger.configure(button, delay_ms):
            self._stop_hold_run()

    def _hold_changed(self):
        self.trigger_choice = self.trigger_box.get()
        # Invalid edits must disable a pending hold too.
        try:
            delay = int(self.vars["trigger_delay_ms"].get())
            check_field("trigger_delay_ms", delay)
        except ValueError:
            self._configure_hold("Off", 500)
        else:
            self._configure_hold(self.trigger_choice, delay)
        self._save_if_valid()

    def _stop_hold_run(self):
        if self.hold_run_id is not None and self.hold_run_id == self.run_id:
            self.engine.stop(RELEASE_STOP)
        self.hold_run_id = None

    def _mouse_hold(self, x, y, button, pressed, when):
        if not pressed and self.click_lock.released_by_hand(button):
            self._status("●  Ready", "accent")
        ignored = pressed and (self._hold_blocked()
                               or winapi.window_at(x, y) in self._own_hwnds())
        if self.hold_trigger.event(button, pressed, when, ignored):
            self._stop_hold_run()

    def _hold_blocked(self):
        return (self.run_id is not None or self.click_lock.held is not None
                or self.picker is not None or self.editor is not None
                or self.hotkey_window is not None or self.root.grab_current() is not None)

    def _check_hold(self):
        if self._hold_blocked():
            self.hold_trigger.cancel()
        elif self.hold_trigger.due(time.perf_counter()):
            self.start(from_hold=True)

    def _update_speed_hint(self):
        if not hasattr(self, "speed_hint"):
            return
        self.speed_label.config(text="Rate" if self.vars["speed_unit"].get() == "cps"
                                else "Click every")
        if self.vars["randomize"].get() and self.random_mode == "range":
            try:
                low = int(self.vars["range_min_ms"].get())
                high = int(self.vars["range_max_ms"].get())
                text = (f"{fmt_number(ms_to_cps(high), 1)} to "
                        f"{fmt_number(ms_to_cps(low), 1)} per second")
                if low > high:
                    text = ""
            except (ValueError, ZeroDivisionError):
                text = ""  # the field shows what's wrong
            self.speed_hint.config(text=text)
            return
        try:
            ms = self._interval_ms()
            if self.vars["speed_unit"].get() == "cps":
                text = f"Every {duration(ms)}"
            else:
                rate = ms_to_cps(ms)
                text = (f"{fmt_number(rate, 1)} per second" if rate >= 1 else
                        f"{fmt_number(rate * 60, 1)} per minute")
            if self.vars["speed_guard"].get() and ms < GUARD_MIN_INTERVAL_MS:
                text = ""
        except ValueError:
            text = ""  # the field shows what's wrong
        self.speed_hint.config(text=text)

    def _unit_changed(self):
        new = LABEL_UNITS[self.unit_box.get()]
        try:
            ms = self._interval_ms()
        except ValueError:
            ms = None
        self.vars["speed_unit"].set(new)
        if ms is not None:
            self._show_interval(ms)
        self._update_speed_hint()
        self._save_if_valid()

    def _preset(self, ms):
        self._show_interval(ms)
        self._save_if_valid()

    def _type_changed(self, save=True):
        sequence = self.vars["position"].get() == "Sequence"
        hold = self.vars["click_type"].get() == "hold"
        self.hold_entry.config(state="normal" if hold and not sequence else "disabled")
        if save:
            self._save_if_valid()

    def _position_changed(self, save=True):
        mode = self.vars["position"].get()
        sequence, rest = mode == "Sequence", mode == "Rest"
        positioned = mode in ("Fixed", "Sequence")
        advanced = self.vars["show_advanced"].get()
        gap = self.kit.px((8, 0))
        for row in (self.xy_row, self.seq_row, self.rest_rows, self.extras_row, self.guard_row,
                    self.window_rows,
                    self.speed_note, self.preset_row, self.base_speed_row, self.random_row):
            row.pack_forget()
        if mode == "Fixed":
            self.xy_row.pack(fill="x")
        elif sequence and advanced:
            self.seq_row.pack(fill="x")
        elif rest and advanced:
            self.rest_rows.pack(fill="x")
        if sequence or rest:
            self.speed_note.config(text="Each step sets its own wait." if sequence else
                                   "Clicks when the mouse rests. See "
                                   + ("Position below." if advanced else "Advanced > Position."))
            self.speed_note.pack(anchor="w")
        else:
            self.preset_row.pack(fill="x", pady=self.kit.px((0, 8)))
            self.base_speed_row.pack(fill="x")
        if advanced:
            if not rest:
                self.random_row.pack(fill="x", pady=gap)
                self.extras_row.pack(fill="x", pady=gap)
                self.guard_row.pack(fill="x", pady=gap)
            self.window_rows.pack(fill="x", pady=gap)
        point_state = "normal" if positioned else "disabled"
        for widget in (self.x_entry, self.y_entry, self.pick_btn, self.show_btn,
                       self.spread_entry, self.return_check, self.guard_check):
            widget.config(state=point_state)
        click_state = "disabled" if sequence else "normal"
        self.button_box.config(state="disabled" if sequence else "readonly")
        for widget in (*self.type_radios, self.burst_entry, self.burst_gap_entry,
                       self.interval_entry):
            widget.config(state=click_state)
        if sequence and advanced:
            self.click_note.pack(anchor="w", pady=self.kit.px((8, 0)))
        else:
            self.click_note.pack_forget()
        self.trigger_note.config(text="Hold to start. Release to stop. Each step sets its own click."
                                 if sequence else "Hold to start. Release to stop.")
        count = len(self.sequence)
        self.seq_label.config(text=f"{count} step{'s' * (count != 1)}" if count else "No steps yet")
        self.window_label.config(text=self._target_name() or "(none chosen)")
        self.focus_check.config(state="normal" if self.vars["use_window"].get() else "disabled")
        self._type_changed(save=False)
        self._random_changed(save=False)
        self._update_advanced_notice()
        self._check_fields()
        if save:
            self._save_if_valid()

    def _random_changed(self, save=True):
        self.random_mode = LABEL_RANDOMS.get(self.random_box.get(), "plus_minus")
        on = self.vars["randomize"].get()
        sequence = self.vars["position"].get() == "Sequence"
        if sequence and self.random_mode == "range":
            self.random_mode = "plus_minus"  # sequences vary each step's own wait
            self.random_box.set(RANDOM_LABELS["plus_minus"])
        self.random_box.config(state="disabled" if sequence or not on else "readonly")
        self.range_frame.pack_forget()
        self.variance_frame.pack_forget()
        (self.range_frame if self.random_mode == "range" else self.variance_frame).pack(side="left")
        ranged = on and self.random_mode == "range" and not sequence
        if not sequence:
            state = "disabled" if ranged else "normal"
            self.interval_entry.config(state=state)
            self.unit_box.config(state="disabled" if ranged else "readonly")
            for button, _ms in self.preset_buttons:
                button.config(state=state)
        self._update_speed_hint()
        if save:
            self._save_if_valid()

    def _range_edited(self):
        self._update_speed_hint()
        self._save_if_valid()

    def _move_pause_changed(self, save=True):
        self._refresh_optional()
        if save:
            self._save_if_valid()

    def _guard_changed(self):
        self._update_speed_hint()
        self._save_if_valid()

    def _topmost_changed(self):
        self.root.attributes("-topmost", self.vars["always_on_top"].get())
        self._save_if_valid()

    def _theme_changed(self):
        self.theme_pref = LABEL_THEMES.get(self.theme_box.get(), "system")
        self._save_if_valid()
        if palette(self.theme_pref) is not self.c:
            self._rebuild()

    def _watch_system_theme(self):
        if self.run_id is None and self.theme_pref == "system" and palette("system") is not self.c:
            self._rebuild()
        self.root.after(3000, self._watch_system_theme)

    def _tab_changed(self, _event=None):
        advanced = self.tabs.select() == str(self.tab_pages[1])
        if advanced != self.vars["show_advanced"].get():
            self._select_tab(advanced)

    def _select_tab(self, advanced):
        if self.run_id is not None:
            return
        self.vars["show_advanced"].set(advanced)
        self._layout(advanced)
        self._position_changed(save=False)
        self.body_canvas.yview_moveto(0)
        self._fit_window()
        self._save_if_valid()

    def _several_spots(self):
        """Basic's way into sequences."""
        self.vars["position"].set("Sequence")
        self.open_cards.add("Position")
        self._select_tab(True)
        self.open_editor()

    def _update_advanced_notice(self):
        try:
            s = self._settings()
        except ValueError:
            s = self.store.current()
        options = active_advanced_options(s)
        visible = bool(options) and not self.vars["show_advanced"].get()
        options.sort(key=lambda name: not name.endswith(" off"))  # weakened safety first
        prefix = "Also on: " if not any(o.endswith(" off") for o in options) else "Note: "
        font = tkfont.Font(font=self.advanced_summary.cget("font"))
        for shown in range(len(options), 0, -1):  # name as many as fit beside the buttons
            more = len(options) - shown
            text = prefix + ", ".join(options[:shown]) + (f" and {more} more" if more else "")
            if font.measure(text) <= self.kit.px(345):
                break
        else:
            text = ""
        self.advanced_summary.config(text=text)
        was_visible = bool(self.advanced_notice.winfo_manager())
        if visible:
            self.advanced_notice.pack(fill="x", pady=self.kit.px((0, 8)), before=self.tabs)
        else:
            self.advanced_notice.pack_forget()
        if visible != was_visible:
            self._fit_window()

    def _reset_advanced(self):
        if self.run_id is not None:
            return
        try:
            try:
                current = self._settings()
            except ValueError:
                # Reset is also an escape hatch from invalid advanced edits.
                basic = dict(interval_ms=self._interval_ms(), speed_unit=self.vars["speed_unit"].get(),
                             button=LABEL_BUTTONS.get(self.button_box.get(), "Left"),
                             click_type=self.vars["click_type"].get(), position=self.vars["position"].get(),
                             repeat_count=self._int_value("repeat_count")
                             if self.optional_on["repeat_count"].get() else 0,
                             sequence=tuple(self.sequence), theme=self.theme_pref,
                             show_advanced=self.vars["show_advanced"].get())
                if basic["position"] == "Fixed":
                    basic.update(x=int(self.vars["x"].get()), y=int(self.vars["y"].get()))
                basic.update({name: getattr(self, name) for name, _ in HOTKEY_ROWS})
                current = replace(self.store.current(), **basic)
            s = reset_advanced_options(current)
            validate(s)
        except ValueError as exc:
            messagebox.showerror("Check your basic settings", str(exc), parent=self.root)
            return
        self.store.update(s)
        self._load(s)
        self._persist()

    def _layout(self, advanced: bool):
        """Two tabs share the same settings; changing tabs never resets a setup."""
        self.tabs.select(self.tab_pages[int(advanced)])
        self.scroll_area.pack_forget()
        self.scroll_area.pack(in_=self.tab_pages[int(advanced)], fill="both", expand=True)
        self.scroll_area.lift(self.tab_pages[int(advanced)])
        for radio in self.type_radios[2:]:
            radio.pack_forget()
            if advanced:
                radio.pack(side="left")
        for widget in (self.hold_entry, self.hold_unit):
            widget.pack_forget()
            if advanced:
                widget.pack(side="left", padx=self.kit.px(4))
        self.basic_repeat_row.pack_forget()
        if not advanced:
            self.basic_repeat_row.pack(fill="x", pady=self.kit.px((8, 0)))
        for radio in self.position_radios[2:]:
            radio.pack_forget()
        self.several_btn.pack_forget()
        if not advanced:
            self.several_btn.pack(side="left")
        if advanced:
            for radio in self.position_radios[2:]:
                radio.pack(side="left", padx=self.kit.px((0, 10)))
        for widget in (*self.layout_left, *self.layout_right, *self.columns):
            widget.pack_forget()
        for row in (self.time_row, self.start_delay_row, self.burst_row, self.trigger_row, self.trigger_note):
            row.pack_forget()
            if advanced:
                row.pack(fill="x", pady=self.kit.px((8, 0)))
        if advanced:
            self.click_note.pack_forget()
        left, right = self.columns
        left.pack(fill="x")
        cards = (self.layout_left[0], self.layout_left[1], self.layout_right[0],
                 self.layout_left[2], self.layout_left[3]) if advanced else self.basic_cards
        stacks = ((left, cards),)

        for column, cards in stacks:
            for card in cards:
                card.pack(in_=column, fill="x", pady=self.kit.px((0, 6)))
                card.lift(column)  # cards were created before the column frames
                self.kit.set_card(card, advanced, card.name in self.open_cards)

    def _set_idle_labels(self):
        c = self.c
        self.hotkey_btn.config(text=f"Hotkeys: {format_hotkey(self.toggle_hotkey)}")
        self.start_btn.config(text=f"Start ({format_hotkey(self.toggle_hotkey)})",
                              bg=c["button"], activebackground=c["button_active"])
        self.pause_btn.config(text=self._pause_text("Pause"), state="disabled")
        self.profile_box.config(state="readonly")
        self._lock_controls(False)

    def _set_running_labels(self):
        c = self.c
        self.start_btn.config(text="Stop (Esc)", bg=c["danger_button"],
                              activebackground=c["danger_active"])
        self.pause_btn.config(text=self._pause_text("Pause"), state="normal")
        self.profile_box.config(state="disabled")
        self._lock_controls(True)

    def _pause_text(self, verb: str) -> str:
        return f"{verb} ({format_hotkey(self.pause_hotkey)})" if self.pause_hotkey else verb

    def _set_stats(self, text: str):
        self.stats_label.config(text=text)
        if text and self.details_visible:
            self.stats_label.pack(anchor="w", pady=self.kit.px((3, 0)))
        else:
            self.stats_label.pack_forget()

    # Profiles -------------------------------------------------------------

    def _refresh_profiles(self):
        self.profile_box.config(values=self.store.names())
        self.profile_box.set(self.store.active)
        self.profile_var.set(self.store.active)
        if self.mini:
            self.mini.refresh()

    def _profile_selected(self):
        self._use_profile(self.profile_box.get())

    def _use_profile(self, name):
        if (self.run_id is not None or name == self.store.active
                or (self.editor and not self.editor.flush())):
            self._refresh_profiles()
            return
        self._save_if_valid()
        self.store.active = name
        self._switch_to_active()

    def fill_profile_menu(self, menu):
        """List the profiles, with the current one checked. Used by the tray and mini view."""
        self.profile_var.set(self.store.active)
        for name in self.store.names():
            menu.add_radiobutton(label=name, variable=self.profile_var, value=name,
                                 command=lambda name=name: self._use_profile(name))

    def _switch_to_active(self):
        self._load(self.store.current())
        self._persist()

    def _persist(self):
        try:
            self._save(self.store)
        except OSError as exc:
            messagebox.showerror("Couldn't save settings", str(exc), parent=self.root)

    def _profile_menu(self):
        menu = self.kit.menu(self.root)
        idle = "normal" if self.run_id is None else "disabled"
        for label, command in (("Duplicate", self._duplicate_profile),
                               ("Rename…", self._rename_profile),
                               ("Delete", self._delete_profile),
                               ("Reset to defaults", self._reset_profile)):
            menu.add_command(label=label, command=command, state=idle)
        menu.add_separator()
        menu.add_command(label="Import…", command=self._import_profile, state=idle)
        menu.add_command(label="Export…", command=self._export_profile)
        button = self.profile_menu_btn
        menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def _ask_name(self, title: str, initial: str, current: str | None = None) -> str | None:
        def check(text):
            name = clean_name(text)
            taken = {k.casefold() for k in self.store.profiles if k != current}
            if name.casefold() in taken:
                raise ValueError(f"There is already a profile called {name}.")
            return name

        return ask_text(self.kit, self.root, title, "Profile name", initial, check)

    def _add_profile(self, name: str, s: Settings):
        try:
            self._save_if_valid()
            self.store.active = self.store.add(name, s)
        except ValueError as exc:
            messagebox.showerror(APP, str(exc), parent=self.root)
            return
        self._switch_to_active()

    def _new_menu(self):
        menu = self.kit.menu(self.root)
        menu.add_command(label="Blank profile…", command=self._new_profile)
        menu.add_separator()
        for template in TEMPLATES:
            menu.add_command(label=template.name + ("…" if template.prompt else ""),
                             command=lambda template=template: self._new_from(template))
        button = self.profile_new_btn
        menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def _new_from(self, template):
        """Create a ready-made profile, then ask for its spot if it needs one."""
        name = self.store.unique_name(template.name)
        self._add_profile(name, template.settings)
        if self.store.active != name or not template.prompt:
            return

        def picked(point):
            if point is None:
                return  # the sentence above Start asks for a spot
            hwnd = self._window_under(point)
            target = winapi.describe_window(hwnd) if hwnd else None
            if target and target["exe"]:
                try:
                    point = winapi.screen_to_client(hwnd, *point)
                    self.target = target
                    self.vars["use_window"].set(True)  # other windows never get clicked
                except OSError:
                    pass  # the window just closed, so keep the spot on the screen
            self.vars["x"].set(str(point[0]))
            self.vars["y"].set(str(point[1]))
            self._position_changed()
            self.show_point(*point)

        self._start_picker(template.prompt, picked)

    def _new_profile(self):
        name = self._ask_name("New profile", self.store.unique_name("Profile"))
        if name:
            self._add_profile(name, Settings())

    def _duplicate_profile(self):
        self._save_if_valid()
        name = self.store.unique_name(f"{self.store.active} copy")
        self._add_profile(name, self.store.profiles[self.store.active])

    def _rename_profile(self):
        old = self.store.active
        name = self._ask_name("Rename profile", old, current=old)
        if name and name != old:
            self.store.rename(old, name)
            self._refresh_profiles()
            self._persist()

    def _delete_profile(self):
        name = self.store.active
        if len(self.store.profiles) == 1:
            messagebox.showinfo(APP, "This is your only profile, so it can't be deleted.",
                                parent=self.root)
            return
        if self.confirm(f"Delete {name}? This can't be undone."):
            self.store.delete(name)
            self._switch_to_active()

    def _reset_profile(self):
        name = self.store.active
        if self.confirm(f"Reset {name} to the default settings? Settings shared by all "
                        "profiles won't change."):
            self.store.profiles[name] = Settings()
            self._switch_to_active()

    def _import_profile(self):
        path = filedialog.askopenfilename(parent=self.root, title="Import profile",
                                          filetypes=[("SteadyClick profile", "*.json")])
        if not path:
            return
        try:
            name, s = import_profile(read_json(Path(path)))
        except (OSError, ValueError) as exc:
            messagebox.showerror("Couldn't import the profile", str(exc), parent=self.root)
            return
        warnings = import_warnings(s)
        if warnings and not messagebox.askyesno(
                APP, f"This profile {' and '.join(warnings)}. Allow this?\n\n"
                     "Choose No to import everything else.",
                parent=self.root, icon="warning", default="no"):
            s = without_warnings(s)
        self._add_profile(self.store.unique_name(name), s)

    def _export_profile(self):
        self._save_if_valid()
        name = self.store.active
        path = filedialog.asksaveasfilename(parent=self.root, title="Export profile",
                                            initialfile=f"{name}.json", defaultextension=".json",
                                            filetypes=[("SteadyClick profile", "*.json")])
        if not path:
            return
        try:
            write_json(Path(path), export_profile(name, self.store.profiles[name]))
        except OSError as exc:
            messagebox.showerror("Couldn't export the profile", str(exc), parent=self.root)

    def confirm(self, question: str, parent=None) -> bool:
        return messagebox.askyesno(APP, question, parent=parent or self.root)

    # Target window -----------------------------------------------------------

    def _target_name(self) -> str:
        if not self.target:
            return ""
        title = self.target["title"] or self.target["exe"]
        return title if len(title) <= 34 else title[:33] + "…"

    def _find_target(self):
        if not self.target:
            return None
        return self.windows.find(self.target["exe"], self.target["cls"], self.target["title"])

    def _own_hwnds(self) -> list[int]:
        windows = [self.root, self.mini.win if self.mini else None, self.preferences_window, self.hotkey_window, self.editor.win if self.editor else None]
        return [winapi.user32.GetParent(w.winfo_id()) for w in windows
                if w is not None and w.winfo_exists() and w.winfo_ismapped()]

    def own_window_rects(self):
        return [winapi.window_rect(hwnd) for hwnd in self._own_hwnds()]

    def _window_under(self, point):
        """The top-level window at a point, unless it's one of ours."""
        hwnd = winapi.window_at(*point)
        if not hwnd or hwnd in self._own_hwnds():
            return None
        return hwnd

    def _choose_window(self):
        def picked(point):
            if point is None:
                return
            hwnd = self._window_under(point)
            if hwnd is None:
                messagebox.showerror(APP, "Choose another program's window.", parent=self.root)
                return
            had_window = self.vars["use_window"].get() and self._find_target()
            if self.vars["use_window"].get() and not had_window:
                self._convert_points(None, hwnd)  # screen points become window points
            self.target = winapi.describe_window(hwnd)
            self.vars["use_window"].set(True)
            self._position_changed()
            if self.editor:
                self.editor.refresh()

        self._start_picker("Click the window to use. Esc cancels.", picked)

    def _use_window_changed(self):
        on = self.vars["use_window"].get()
        if on and not self.target:
            self.vars["use_window"].set(False)
            self._choose_window()
            return
        hwnd = self._find_target()
        if hwnd:
            # Keep every point where it is on screen while switching coordinate systems.
            self._convert_points(hwnd, None) if not on else self._convert_points(None, hwnd)
        self._position_changed()
        if self.editor:
            self.editor.refresh()

    def _convert_points(self, from_hwnd, to_hwnd):
        def convert(x, y):
            if from_hwnd:
                x, y = winapi.WindowFinder.to_screen(from_hwnd, x, y)
            if to_hwnd:
                x, y = winapi.screen_to_client(to_hwnd, x, y)
            return x, y

        try:
            x, y = convert(int(self.vars["x"].get()), int(self.vars["y"].get()))
            self.vars["x"].set(str(x))
            self.vars["y"].set(str(y))
        except (ValueError, OSError):
            pass
        try:
            self.sequence = [replace(s, x=p[0], y=p[1])
                             for s, p in ((s, convert(s.x, s.y)) for s in self.sequence)]
        except OSError:
            pass

    def coordinate_note(self) -> str:
        if self.vars["use_window"].get() and self.target:
            return f"Positions are measured from the top-left corner of {self._target_name()}."
        return "Positions are in screen pixels."

    def recording_frame(self):
        """(screen-to-step converter or None, problem message or None) for the recorder."""
        if not self.vars["use_window"].get():
            return None, None
        hwnd = self._find_target()
        if not hwnd:
            return None, f"Open {self._target_name()} first, or turn off Target window."
        return (lambda x, y: winapi.screen_to_client(hwnd, x, y)), None

    # Picking and showing points ---------------------------------------------

    def _start_picker(self, prompt, done, extra_hide=()):
        if self.picker is not None:
            return

        def finished(point):
            self.picker = None
            done(point)

        self.picker = Picker(self.kit, prompt, finished, [self.root, *extra_hide])

    def pick_point(self, prompt, done, extra_hide=()):
        """Pick a point and hand back step coordinates (window-relative when enabled)."""
        def picked(point):
            if point is None:
                return done(None)
            if not self.vars["use_window"].get():
                return done(point)
            hwnd = self._find_target()
            if not hwnd or self._window_under(point) != hwnd:
                messagebox.showerror(APP, f"That spot isn't inside {self._target_name()}. "
                                          "Pick a spot in that window, or choose another window.",
                                     parent=self.root)
                return done(None)
            done(winapi.screen_to_client(hwnd, *point))

        self._start_picker(prompt, picked, extra_hide)

    def _pick_fixed(self):
        def picked(point):
            if point is None:
                return
            self.vars["x"].set(str(point[0]))
            self.vars["y"].set(str(point[1]))
            self._save_if_valid()
            self.show_point(*point)

        self.pick_point("Click the spot you want. Esc cancels.", picked)

    def _show_fixed(self):
        try:
            self.show_point(int(self.vars["x"].get()), int(self.vars["y"].get()))
        except ValueError:
            messagebox.showerror("Check the spot", "Enter whole numbers for X and Y.",
                                 parent=self.root)

    def show_point(self, x: int, y: int):
        if self.vars["use_window"].get() and self.target:
            hwnd = self._find_target()
            if not hwnd:
                messagebox.showerror(APP, f"{self._target_name()} isn't open.", parent=self.root)
                return
            x, y = winapi.WindowFinder.to_screen(hwnd, x, y)
        if not self._on_screen(x, y):
            messagebox.showerror("Check the spot", "This spot is outside your screens.",
                                 parent=self.root)
            return
        self._clear_marker()
        self.marker = Marker(self.kit, x, y)

    @staticmethod
    def _on_screen(x, y) -> bool:
        left, top, width, height = winapi.virtual_screen()
        return left <= x < left + width and top <= y < top + height

    def _clear_marker(self):
        if self.marker:
            self.marker.close()
            self.marker = None

    def show_steps(self, steps) -> str:
        """Mark every step on screen, or hide the marks again. Returns a message."""
        if isinstance(self.marker, StepMarkers) and self.marker.win is not None:
            self._clear_marker()
            return ""
        try:
            points = self._screen_points([(step.x, step.y) for step in steps])
        except ValueError as exc:
            return str(exc)
        shown = [(i, point) for i, point in enumerate(points, 1) if self._on_screen(*point)]
        self._clear_marker()
        if shown:
            self.marker = StepMarkers(self.kit, shown)
        hidden = len(points) - len(shown)
        return f"{hidden} step{'s are' if hidden != 1 else ' is'} outside your screens." \
            if hidden else ""

    def _screen_points(self, points):
        if not (self.vars["use_window"].get() and self.target):
            return points
        hwnd = self._find_target()
        if not hwnd:
            raise ValueError(f"{self._target_name()} isn't open.")
        return [winapi.WindowFinder.to_screen(hwnd, x, y) for x, y in points]

    # Mini view -----------------------------------------------------------

    def _status(self, text, color):
        self.status = (text, color)
        self.status_label.config(text=text, fg=self.c[color])
        if self.mini:
            self.mini.refresh()

    def _cursor_on_app(self) -> bool:
        try:
            return self.engine._mouse.over_app(*self.engine._mouse.position())
        except OSError:
            return False

    def enter_mini(self, points=()):
        """Swap the main window for the mini view.

        Follow mouse clicks whatever is under the cursor, so during such a run the
        main window can't vanish from beneath it: wait until the cursor leaves.
        """
        if self.mini:
            return
        if (self.running and self.run_settings.position == "Cursor" and self._cursor_on_app()):
            self.mini_pending = True
            return
        self.mini_pending = False
        self.mini = MiniView(self, points)
        self.root.withdraw()

    def leave_mini(self):
        if not self.mini:
            return
        self.root.deiconify()
        self.root.lift()
        self.mini.leaving = True
        self._finish_leaving()

    def _finish_leaving(self):
        """As in enter_mini: don't uncover what's behind the bar mid-run."""
        if (self.running and self.run_settings.position == "Cursor"
                and self.mini.contains(*self.root.winfo_pointerxy())):
            return  # _drain tries again
        self.mini.close()
        self.mini = None

    def _mini_for_run(self, s):
        """Prepare the mini view for a run, keeping it off the spots being clicked."""
        self.mini_pending = False
        if s.position in ("Cursor", "Rest"):
            points = []
        else:
            spots = [(s.x, s.y)] if s.position == "Fixed" else [(p.x, p.y) for p in s.sequence]
            try:
                points = self._screen_points(spots)
            except (ValueError, OSError):
                points = []
        if self.mini:
            self.mini.avoid(points)
        elif s.mini_view and self.picker is None and self.root.grab_current() is None:
            if s.position == "Cursor":
                self.mini_pending = True  # the first click proves the cursor has left
            else:
                self.enter_mini(points)

    # Sequence editor host --------------------------------------------------

    @property
    def running(self) -> bool:
        return self.run_id is not None

    def set_sequence(self, steps: list[Step]):
        self.sequence = list(steps)
        self._position_changed()

    def open_editor(self):
        if self.editor is not None:
            self.editor.win.lift()
            return
        self.editor = SequenceEditor(self)

    def editor_closed(self):
        self.editor = None

    # Running ------------------------------------------------------------

    def toggle(self):
        if self.run_id is None:
            self.start()
        else:
            self.hold_trigger.cancel()
            self.engine.stop()

    def start(self, from_hold=False):
        if not from_hold:
            self.hold_trigger.cancel()
        if self.run_id is not None:
            return
        self._release_lock()
        if self.editor and self.editor.recorder:
            return
        if self.editor and not self.editor.flush():
            self._show_window()
            self.editor.win.lift()
            messagebox.showerror("Check your sequence", self.editor.status.cget("text"),
                                 parent=self.editor.win)
            return
        try:
            s = self._settings()
            self._preflight(s)
            self.store.update(s)
            self._save(self.store)
        except ValueError as exc:
            if self.mini:
                self._show_window()
            messagebox.showerror("Check your settings", str(exc), parent=self.root)
            self._check_fields()
            self._focus_problem()
            return
        except OSError as exc:
            messagebox.showerror("Couldn't save settings", str(exc), parent=self.root)
            return
        self._clear_marker()  # or the run would click the marks
        self._mini_for_run(s)
        self.root.update_idletasks()
        run_id = self.engine.start(s)
        if run_id is None:
            return  # the previous run is still shutting down
        self.run_id = run_id
        self.hold_run_id = run_id if from_hold else None
        self.run_settings = s
        self.paused = False
        self.count_label.config(text="0 clicks")
        self._set_stats("")
        self._set_running_labels()
        if self.editor:
            self.editor.refresh(self.editor.selection())

    def _preflight(self, s: Settings):
        ranged = s.randomize and s.random_mode == "range" and has_speed(s)
        if ranged and s.range_min_ms < effective_min_interval_ms(s):
            raise ValueError(f"With the speed cap on, the shortest wait is {GUARD_MIN_INTERVAL_MS:g} ms. "
                             "Raise it, or turn off the cap in Advanced > Safety.")
        if not ranged and has_speed(s) and s.interval_ms < effective_min_interval_ms(s):
            raise ValueError(f"The cap is {ms_to_cps(GUARD_MIN_INTERVAL_MS):g} clicks per second. "
                             "Slow down, or turn it off in Advanced > Safety.")
        if s.position == "Sequence" and not s.sequence:
            raise ValueError("The sequence has no steps yet. Click Edit sequence to add some.")
        if s.position == "Rest" and s.trigger_button != "Off":
            raise ValueError("Rest to click doesn't work with Start on hold. "
                             "Turn Start on hold off in Advanced > Click.")
        if needs_spot(s):
            raise ValueError("Use Pick spot to choose where to click.")
        if s.use_window:
            if not self.target:
                raise ValueError("Choose a window first, or turn off Target window.")
            if not self._find_target():
                raise ValueError(f"{self._target_name()} isn't open.")
        elif s.position == "Fixed":
            left, top, width, height = winapi.virtual_screen()
            if not (left <= s.x < left + width and top <= s.y < top + height):
                raise ValueError("The fixed spot is outside your screens. Pick it again.")

    def _engine_event(self, kind, run_id, data):
        if run_id != self.run_id:
            return
        if kind == "rest":
            if self.rest_ring is None:
                self.rest_ring = RestRing(self.kit)
            self.rest_ring.show(data["fraction"], data["point"])
            return
        if kind == "state":
            state = data["state"]
            if self.rest_ring and state is not State.RUNNING:
                self.rest_ring.show(None, (0, 0))
            text, color, verb = {
                State.RUNNING: ("Running", "accent", "Pause"),
                State.WAITING: ("Waiting", "accent", "Pause"),
                State.PAUSED: (self._paused_text(data), "warn", "Resume"),
                State.BLOCKED: ("Move the mouse to your target" if data.get("over_app") else
                                f"Waiting. Switch to {data.get('window', 'the window')}", "warn",
                                "Pause"),
            }.get(state, (None, None, None))
            if text:
                self.paused = state is State.PAUSED
                self._status(f"●  {text}", color)
                self.pause_btn.config(text=self._pause_text(verb))
        elif kind == "countdown":
            self._status(f"●  Starting in {data['seconds']} sec", "accent")
        elif kind in ("progress", "finished"):
            self.count_label.config(text=f"{data['clicks']:,} click{'s' * (data['clicks'] != 1)}")
            self._set_stats(self._stats_text(data))
            if self.mini:
                self.mini.refresh()
            elif kind == "progress" and self.mini_pending and data["clicks"]:
                self.enter_mini([self.root.winfo_pointerxy()])
            if kind == "finished":
                self.mini_pending = self.paused = False
                self.hold_run_id = None
                self.run_id = None
                if self.rest_ring:
                    self.rest_ring.close()
                    self.rest_ring = None
                self._status(f"●  {data['reason']}", "muted")
                self._set_idle_labels()
                if self.editor:
                    self.editor.refresh(self.editor.selection())
                self._alert(data)

    def _alert(self, data):
        """Say that a run ended, unless the user ended it."""
        reason = data["reason"]
        if not self.vars["finish_alert"].get() or reason in USER_STOPS:
            return
        winapi.play_alert(reason in (FINISHED, TIME_UP))
        if self.tray_on:
            try:
                self.root.tk.call("tk", "sysnotify", APP,
                                  f"{reason.rstrip('.')}. {self.count_label.cget('text')}.")
            except tk.TclError:
                pass  # notifications can be turned off in Windows

    @staticmethod
    def _paused_text(data: dict) -> str:
        if not data.get("by_mouse"):
            return "Paused"
        wait = data.get("resume_after_s")
        if wait:
            return f"Paused: you moved the mouse. Resumes {wait} sec after it stops"
        return "Paused: you moved the mouse"

    def _remaining_text(self, d: dict) -> str | None:
        s = self.run_settings
        if s is None:
            return None
        left = []
        if s.repeat_count:
            count = s.repeat_count - d["loops"]
            left.append(f"{plural(count, unit(s))} left")
        if s.time_limit_s:
            left.append(f"{fmt_duration(max(0, s.time_limit_s - d['active_s']))} left")
        return ", ".join(left) or None

    def _stats_text(self, d: dict) -> str:
        parts = []
        if self.run_settings and self.run_settings.position == "Rest":
            pass  # the user sets the pace
        elif self.run_settings and self.run_settings.position == "Sequence":
            name = self.run_settings.sequence[d["step"] - 1].name if d["step"] else ""
            parts.append(f"Loop {d['loops'] + 1}, step {d['step']} of {d['steps']}"
                         + (f" ({name})" if name else ""))
            if d["late_ms"] is not None:
                parts.append(f"{fmt_number(d['late_ms'], 1)} ms late on average")
        else:
            cps = d["current_cps"] or d["average_cps"]
            if cps:
                parts.append(f"Measured: {fmt_number(cps, 2)} per second")
            if d["mean_interval_ms"]:
                parts.append(f"average wait {fmt_number(d['mean_interval_ms'], 1)} ms")
            if d["jitter_ms"] is not None:
                parts.append(f"varies by {fmt_number(d['jitter_ms'], 1)} ms")
        if d["active_s"]:
            parts.append(fmt_duration(d["active_s"]))
        if self.run_id is not None:
            remaining = self._remaining_text(d)
            if remaining:
                parts.append(remaining)
        return "   ".join(parts)

    # Hotkeys ------------------------------------------------------------

    def _combo(self, combo: str):
        key = combo.rsplit("+", 1)[-1]
        if key == "esc":
            self.hold_trigger.cancel()
            self._release_lock()
        if self.capturing:
            self._finish_capture(combo)
            if key == "esc" and self.run_id is not None:
                self.engine.stop()
            return
        if key == "esc":
            if self.picker:
                self.picker.finish(False)
            if self.editor and self.editor.recorder:
                self.editor.stop_recording()
            self.engine.stop()
        elif self.hotkey_window is not None or (self.editor and self.editor.recorder):
            return  # don't start a run while editing hotkeys or recording
        elif combo == self.toggle_hotkey:
            self.toggle()
        elif combo == self.pause_hotkey:
            self.engine.toggle_pause()
        elif combo == self.start_hotkey:
            self.start()
        elif combo == self.stop_hotkey:
            self.hold_trigger.cancel()
            self.engine.stop()
        elif combo == self.lock_hotkey:
            self._toggle_lock()

    # Click lock ---------------------------------------------------------

    def _toggle_lock(self):
        if self.running or self._release_lock():
            return
        if self._cursor_on_app():
            self._status("●  Move the mouse to your target", "warn")
            return
        button = LABEL_BUTTONS.get(self.button_box.get(), "Left")
        try:
            self.click_lock.press(button)
        except OSError as exc:
            self._status(f"●  {exc}", "warn")
            return
        self.hold_trigger.cancel()
        self._status(f"●  Holding the {button.lower()} button", "warn")

    def _release_lock(self) -> bool:
        try:
            released = self.click_lock.release()
        except OSError as exc:
            self._status(f"●  {exc}", "warn")
            return True
        if released:
            self._status("●  Ready", "accent")
        return released

    def _check_lock(self):
        """Screen corners let go of a locked button, just as they stop a run."""
        if self.click_lock.held and self.vars["corner_failsafe"].get():
            try:
                if self.click_lock.at_corner():
                    self._release_lock()
            except OSError:
                self._release_lock()

    def _open_hotkeys(self):
        if self.hotkey_window is not None:
            self.hotkey_window.lift()
            return
        kit = self.kit
        win = kit.toplevel(self.root, "Hotkeys")
        self.hotkey_window = win
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", self._close_hotkeys)
        body = kit.frame(win)
        body.pack(padx=kit.px(18), pady=kit.px(14))
        self.hotkey_rows = {}
        for row_index, (field, title) in enumerate(HOTKEY_ROWS):
            kit.label(body, title).grid(row=row_index, column=0, sticky="w", pady=kit.px(4))
            value = kit.label(body, "", bold=True)
            value.grid(row=row_index, column=1, sticky="w", padx=kit.px(16))
            kit.small_button(body, "Change", lambda f=field: self._start_capture(f)).grid(
                row=row_index, column=2, padx=kit.px((0, 4)))
            if field != "toggle_hotkey":
                kit.small_button(body, "Clear", lambda f=field: self._set_hotkey(f, "")).grid(
                    row=row_index, column=3)
            self.hotkey_rows[field] = value
        last = len(HOTKEY_ROWS)
        kit.label(body, "Emergency stop").grid(row=last, column=0, sticky="w", pady=kit.px(4))
        kit.label(body, "Esc", bold=True).grid(row=last, column=1, sticky="w", padx=kit.px(16))
        kit.muted(body, "always available").grid(row=last, column=2, columnspan=2, sticky="w")
        self.hotkey_note = kit.muted(body, "Combinations like Ctrl+F6 also work. "
                                           "Start only and Stop only are optional.\n"
                                           "Click lock holds the mouse button down until you "
                                           "press its key again.")
        self.hotkey_note.config(justify="left")
        self.hotkey_note.grid(row=last + 1, column=0, columnspan=4, sticky="w",
                              pady=kit.px((10, 0)))
        self._refresh_hotkey_rows()

    def _refresh_hotkey_rows(self):
        if self.hotkey_window is None:
            return
        for field, widget in self.hotkey_rows.items():
            if field == self.capturing:
                widget.config(text="Press keys…", fg=self.c["danger"])
            else:
                widget.config(text=format_hotkey(getattr(self, field)), fg=self.c["ink"])

    def _start_capture(self, field: str):
        self.capturing = field
        self.hotkey_note.config(text="Press a key or combination. Esc cancels.",
                                fg=self.c["muted"])
        self._refresh_hotkey_rows()

    def _finish_capture(self, combo: str):
        field, self.capturing = self.capturing, None
        if combo.rsplit("+", 1)[-1] != "esc":
            self._set_hotkey(field, combo)
        else:
            self.hotkey_note.config(text="Not changed.", fg=self.c["muted"])
            self._refresh_hotkey_rows()

    def _set_hotkey(self, field: str, combo: str):
        used = {getattr(self, f): title for f, title in HOTKEY_ROWS if f != field}
        message = None
        try:
            check_field(field, combo)
            if combo and combo in used:
                message = f"{format_hotkey(combo)} is already used for {used[combo]}."
        except ValueError as exc:
            message = str(exc)
        if message:
            self.hotkey_note.config(text=message, fg=self.c["danger"])
        else:
            setattr(self, field, combo)
            self.hotkey_note.config(text="Saved.", fg=self.c["muted"])
            self._save_if_valid()
        self._refresh_hotkey_rows()
        if self.run_id is None:
            self._set_idle_labels()
        else:
            self.hotkey_btn.config(text=f"Hotkeys: {format_hotkey(self.toggle_hotkey)}")

    def _close_hotkeys(self):
        self.capturing = None
        if self.hotkey_window is not None:
            self.hotkey_window.destroy()
            self.hotkey_window = None

    # Tray ---------------------------------------------------------------

    def _tray_supported(self) -> bool:
        try:
            return bool(self.root.tk.call("namespace", "exists", "::tk::systray"))
        except tk.TclError:
            return False

    def _tray_changed(self):
        self._sync_tray()
        self._save_if_valid()

    def _sync_tray(self):
        want = self.vars["tray"].get() and self._tray_supported()
        if want and not self.tray_on:
            self.tray_image = photo(round(16 * self.scale))
            self.root.tk.call("tk", "systray", "create", "-image", self.tray_image, "-text", APP,
                              "-button1", self.root.register(self._show_window),
                              "-button3", self.root.register(self._tray_menu))
            self.tray_on = True
        elif not want and self.tray_on:
            self.root.tk.call("tk", "systray", "destroy")
            self.tray_on = False
            self._show_window()

    def _on_unmap(self, event):
        if event.widget is self.root and self.tray_on and self.root.state() == "iconic":
            self.root.after_idle(self.root.withdraw)

    def _show_window(self):
        self.leave_mini()
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def _tray_menu(self):
        menu = self.kit.menu(self.root)
        menu.add_command(label=f"Show {APP}", command=self._show_window)
        menu.add_separator()
        menu.add_command(label="Stop" if self.running else "Start", command=self.toggle)
        menu.add_command(label="Pause / Resume", command=self.engine.toggle_pause,
                         state="normal" if self.running else "disabled")
        profiles = self.kit.menu(menu)
        self.fill_profile_menu(profiles)
        menu.add_cascade(label="Profile", menu=profiles,
                         state="disabled" if self.running else "normal")
        menu.add_separator()
        menu.add_command(label="Exit", command=self.close)
        x, y = self.root.winfo_pointerxy()
        menu.tk_popup(x, y)

    # Plumbing -----------------------------------------------------------

    def _drain(self):
        try:
            while True:
                event = self.events.get_nowait()
                if event[0] == "combo":
                    self._combo(event[1])
                elif event[0] == "engine":
                    self._engine_event(*event[1:])
                elif event[0] == "mouse_hold":
                    self._mouse_hold(*event[1:])
        except queue.Empty:
            pass
        self._check_hold()
        self._check_lock()
        if self.mini and self.mini.leaving:
            self._finish_leaving()
        self.root.after(50, self._drain)

    def close(self):
        self._release_lock()
        self.mouse_listener.stop()
        if self.editor:
            self.editor.close()
        self.engine.stop()
        self.engine.join(2.0)  # make sure every held button is released
        self._save_if_valid()  # a field being edited hasn't lost focus yet
        self.listener.stop()
        if self.tray_on:
            self.root.tk.call("tk", "systray", "destroy")
        self.root.destroy()


def run():
    root = tk.Tk()
    MainWindow(root)
    root.mainloop()
