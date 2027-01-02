"""Settings model, validation, profiles, and storage.

The settings file holds app-wide preferences plus any number of named
profiles. Each profile is a full click setup. Files are JSON with a schema
number; older files are migrated on load. A field that is missing or
invalid falls back to its default without discarding the rest of the file.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields, replace
import json
import os
from pathlib import Path
import sys
import tempfile

from .hotkeys import parse_hotkey

APP = "SteadyClick"
SCHEMA = 3
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_PROFILES = 100
MAX_STEPS = 1000
MAX_NAME = 40
DEFAULT_PROFILE = "Default"
EXPORT_KEY = "steadyclick_profile"

BUTTONS = ("Left", "Right", "Middle", "Back", "Forward")
CLICK_TYPES = ("single", "double", "triple", "hold")
STEP_TYPES = (*CLICK_TYPES, "scroll_down", "scroll_up", "drag")  # sequence steps can do more
POSITIONS = ("Cursor", "Fixed", "Sequence", "Rest")  # Rest clicks when the mouse stops moving
SPEED_UNITS = ("ms", "s", "min", "cps")
THEMES = ("system", "light", "dark")
RANDOM_MODES = ("plus_minus", "range")
TRIGGER_BUTTONS = ("Off", "Left", "Right")
HOTKEY_FIELDS = ("toggle_hotkey", "pause_hotkey", "start_hotkey", "stop_hotkey",
                 "lock_hotkey")


@dataclass(frozen=True)
class Step:
    """One point in a sequence. delay_ms is the wait after the step finishes."""
    x: int = 0
    y: int = 0
    button: str = "Left"
    click_type: str = "single"
    hold_ms: int = 100  # for a drag, how long the trip takes
    delay_ms: int = 500
    name: str = ""  # optional label, shown in the editor and while running
    repeat: int = 1  # times to do the step, each followed by its wait
    amount: int = 3  # wheel notches to scroll
    to_x: int = 0  # where a drag ends
    to_y: int = 0


@dataclass(frozen=True)
class Settings:
    interval_ms: float = 100.0
    speed_unit: str = "ms"
    randomize: bool = False
    random_mode: str = "plus_minus"  # "range" picks each wait between the two values below
    variance_ms: int = 20
    range_min_ms: int = 80
    range_max_ms: int = 150
    button: str = "Left"
    click_type: str = "single"
    hold_ms: int = 100
    burst_count: int = 1
    burst_gap_ms: int = 20
    start_delay_s: int = 0
    repeat_count: int = 0
    time_limit_s: int = 0
    position: str = "Cursor"
    x: int = 0
    y: int = 0
    spread_px: int = 0
    return_cursor: bool = False
    sequence: tuple[Step, ...] = field(default_factory=tuple)
    rest_ms: int = 1000  # Rest mode: how long the mouse has to stay still
    rest_px: int = 8  # and how much it may move and still count as resting
    spot_guard: bool = False  # Fixed and Sequence modes: stop if a spot looks different
    use_window: bool = False  # tie clicks to one program's window
    window_exe: str = ""
    window_cls: str = ""
    window_title: str = ""
    focus_guard: bool = True
    speed_guard: bool = True
    trigger_button: str = "Off"
    trigger_delay_ms: int = 500
    # App-wide preferences (shared by every profile)
    toggle_hotkey: str = "f6"
    pause_hotkey: str = "f7"
    start_hotkey: str = ""  # optional; F6 still toggles
    stop_hotkey: str = ""
    lock_hotkey: str = ""  # optional; holds the button down until pressed again
    corner_failsafe: bool = True
    pause_on_move: bool = False  # Fixed and Sequence modes only
    resume_after_s: int = 0  # 0 = wait for Resume
    always_on_top: bool = False
    show_advanced: bool = False
    theme: str = "system"
    tray: bool = False
    mini_view: bool = False  # shrink to the mini view while running
    finish_alert: bool = False  # sound and notification when a run ends by itself


APP_FIELDS = (*HOTKEY_FIELDS, "corner_failsafe",
              "pause_on_move", "resume_after_s", "always_on_top",
              "show_advanced", "theme", "tray", "mini_view", "finish_alert")
PROFILE_FIELDS = tuple(f.name for f in fields(Settings) if f.name not in APP_FIELDS)

# Speed guard: unless the user turns it off, never click faster than this.
GUARD_MIN_INTERVAL_MS = 10.0
INTERVAL_RANGE = (1.0, 3_600_000.0)

_INT_RANGES = {
    "variance_ms": (0, 3_600_000), "hold_ms": (1, 60_000), "start_delay_s": (0, 3600),
    "repeat_count": (0, 10_000_000), "time_limit_s": (0, 86_400), "spread_px": (0, 500),
    "x": (-100_000, 100_000), "y": (-100_000, 100_000), "burst_count": (1, 1000),
    "burst_gap_ms": (1, 60_000), "delay_ms": (0, 3_600_000), "range_min_ms": (1, 3_600_000),
    "range_max_ms": (1, 3_600_000), "resume_after_s": (0, 3600),
    "trigger_delay_ms": (1, 60_000), "rest_ms": (200, 60_000), "rest_px": (1, 200),
    "repeat": (1, 1000), "amount": (1, 100), "to_x": (-100_000, 100_000),
    "to_y": (-100_000, 100_000),
}
_CHOICES = {"speed_unit": SPEED_UNITS, "button": BUTTONS, "click_type": CLICK_TYPES,
            "position": POSITIONS, "theme": THEMES, "random_mode": RANDOM_MODES,
            "trigger_button": TRIGGER_BUTTONS}
_TEXT_LIMITS = {"name": 40, "window_exe": 260, "window_cls": 256, "window_title": 512}
_LABELS = {
    "interval_ms": "The interval", "variance_ms": "The random variation",
    "hold_ms": "The hold time", "start_delay_s": "The start delay", "repeat_count": "The limit",
    "time_limit_s": "The time limit", "spread_px": "The position variation", "x": "X", "y": "Y",
    "burst_count": "The burst count", "burst_gap_ms": "The burst gap",
    "delay_ms": "The wait after a step", "range_min_ms": "The shortest wait",
    "range_max_ms": "The longest wait", "resume_after_s": "The resume delay",
    "trigger_delay_ms": "The hold delay", "rest_ms": "The rest time",
    "rest_px": "The movement allowed", "repeat": "The repeat count",
    "amount": "The scroll amount", "to_x": "The end X", "to_y": "The end Y",
}


def check_field(name: str, value) -> None:
    """Raise ValueError with a readable message if one field is invalid."""
    label = _LABELS.get(name, name.replace("_", " ").capitalize())
    if name == "interval_ms":
        low, high = INTERVAL_RANGE
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError(f"{label} must be between {low:g} and {high:,.0f} ms.")
    elif name in _INT_RANGES:
        low, high = _INT_RANGES[name]
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{label} must be a whole number from {low:,} to {high:,}.")
    elif name in _CHOICES:
        if value not in _CHOICES[name]:
            raise ValueError(f"{label} has an unknown value.")
    elif name in HOTKEY_FIELDS:
        if not isinstance(value, str):
            raise ValueError(f"{label} isn't a hotkey.")
        if value:
            parse_hotkey(value)
    elif name == "name":
        if not isinstance(value, str) or not value.isprintable():
            raise ValueError("The step name has characters that can't be used.")
        if len(value) > _TEXT_LIMITS[name]:
            raise ValueError(f"A step name can have up to {_TEXT_LIMITS[name]} characters.")
    elif name in _TEXT_LIMITS:
        if not isinstance(value, str) or len(value) > _TEXT_LIMITS[name] or "\0" in value:
            raise ValueError(f"{label} isn't valid.")
    elif name == "sequence":
        if not isinstance(value, tuple) or len(value) > MAX_STEPS:
            raise ValueError(f"A sequence can have up to {MAX_STEPS:,} steps.")
        for step in value:
            check_step(step)
    elif type(value) is not bool:
        raise ValueError(f"{label} must be on or off.")


def check_step(step: Step) -> None:
    if not isinstance(step, Step):
        raise ValueError("This sequence step isn't valid.")
    if step.click_type not in STEP_TYPES:
        raise ValueError("The step has an unknown action.")
    for f in fields(Step):
        if f.name != "click_type":
            check_field(f.name, getattr(step, f.name))


def validate(s: Settings) -> None:
    for f in fields(Settings):
        check_field(f.name, getattr(s, f.name))
    keys = [k for k in (getattr(s, name) for name in HOTKEY_FIELDS) if k]
    if len(set(keys)) != len(keys):
        raise ValueError("Each hotkey needs a different key.")
    if not s.toggle_hotkey:
        raise ValueError("Set a Start / Stop hotkey.")
    if s.range_min_ms > s.range_max_ms:
        raise ValueError("The shortest wait can't be longer than the longest wait.")


def effective_min_interval_ms(s: Settings) -> float:
    return GUARD_MIN_INTERVAL_MS if s.speed_guard else INTERVAL_RANGE[0]


def uses_range(s: Settings) -> bool:
    """A random range replaces the Speed interval (sequences use their own waits)."""
    return s.randomize and s.random_mode == "range" and has_speed(s)


def has_speed(s: Settings) -> bool:
    """Whether the Speed interval applies. Sequences and Rest set their own pace."""
    return s.position in ("Cursor", "Fixed")


def target_interval_ms(s: Settings) -> float:
    """The average wait a run aims for, used to measure drift."""
    return (s.range_min_ms + s.range_max_ms) / 2 if uses_range(s) else s.interval_ms


# Parsing untrusted data -----------------------------------------------------

def step_from_dict(raw) -> Step | None:
    if not isinstance(raw, dict):
        return None
    defaults = Step()
    values = {f.name: raw.get(f.name, getattr(defaults, f.name)) for f in fields(Step)}
    try:
        check_field("name", values["name"])
    except ValueError:
        values["name"] = ""  # a bad label is no reason to lose the step
    try:
        step = Step(**values)
        check_step(step)
    except (ValueError, TypeError):
        return None
    return step


def _parse_value(name: str, value):
    if name == "interval_ms" and type(value) is int:
        try:
            return float(value)
        except OverflowError:
            raise ValueError from None
    if name == "sequence":
        if not isinstance(value, list):
            raise ValueError
        steps = (step_from_dict(item) for item in value[:MAX_STEPS])
        return tuple(step for step in steps if step is not None)
    return value


def from_dict(raw, legacy_scale: float = 1.0) -> Settings:
    """Build Settings from untrusted data, keeping every field that is valid.

    legacy_scale converts coordinates saved by versions that ran without
    high-DPI support (schema 2 and older) into real screen pixels.
    """
    if not isinstance(raw, dict):
        return Settings()
    raw = _migrate_flat(raw, legacy_scale)
    defaults = Settings()
    values = {}
    for f in fields(Settings):
        fallback = getattr(defaults, f.name)
        try:
            value = _parse_value(f.name, raw.get(f.name, fallback))
            check_field(f.name, value)
        except ValueError:
            value = fallback
        values[f.name] = value
    settings = Settings(**values)
    try:
        validate(settings)
    except ValueError:
        settings = replace(settings, **{k: getattr(defaults, k) for k in HOTKEY_FIELDS},
                           range_min_ms=defaults.range_min_ms, range_max_ms=defaults.range_max_ms)
    return settings


def _migrate_flat(raw: dict, legacy_scale: float) -> dict:
    """Upgrade one flat settings dict from schema 1 or 2."""
    raw = dict(raw)
    schema = raw.get("schema", 1)
    if type(schema) is not int:
        schema = 1
    if schema < 2:
        clicks = raw.pop("clicks_per_action", 1)
        raw.setdefault("click_type", "double" if clicks == 2 else "single")
        if "hotkey" in raw:
            raw.setdefault("toggle_hotkey", raw.pop("hotkey"))
    if schema < 3 and legacy_scale != 1.0:
        for axis in ("x", "y"):
            if type(raw.get(axis)) is int:
                raw[axis] = round(raw[axis] * legacy_scale)
    return raw


def to_dict(s: Settings, names=None) -> dict:
    data = asdict(s)
    if names is not None:
        data = {k: data[k] for k in names}
    if "sequence" in data:
        data["sequence"] = [dict(step) for step in data["sequence"]]
    return data


def clean_name(name) -> str:
    """Validate a profile name. Raises ValueError with a readable message."""
    if not isinstance(name, str):
        raise ValueError("Profile names must be text.")
    name = " ".join(name.split())
    if not name:
        raise ValueError("Enter a name for the profile.")
    if len(name) > MAX_NAME:
        raise ValueError(f"Profile names can be up to {MAX_NAME} characters.")
    if not name.isprintable():
        raise ValueError("Profile names can't contain control characters.")
    return name


# Profiles -----------------------------------------------------------------

@dataclass
class Store:
    """Everything in the settings file: app preferences and named profiles."""
    app: Settings = field(default_factory=Settings)
    profiles: dict[str, Settings] = field(default_factory=lambda: {DEFAULT_PROFILE: Settings()})
    active: str = DEFAULT_PROFILE

    def current(self) -> Settings:
        """The active profile combined with the app preferences."""
        return self.compose(self.active)

    def compose(self, name: str) -> Settings:
        profile = self.profiles[name]
        return replace(profile, **{k: getattr(self.app, k) for k in APP_FIELDS})

    def update(self, s: Settings) -> None:
        """Store edited settings into the active profile and the app preferences."""
        self.app = s
        self.profiles[self.active] = s

    def names(self) -> list[str]:
        return sorted(self.profiles, key=str.casefold)

    def unique_name(self, base: str) -> str:
        base = clean_name(base)[:MAX_NAME - 4]
        name, n = base, 2
        while name.casefold() in {k.casefold() for k in self.profiles}:
            name, n = f"{base} {n}", n + 1
        return name

    def add(self, name: str, s: Settings) -> str:
        if len(self.profiles) >= MAX_PROFILES:
            raise ValueError(f"You can keep up to {MAX_PROFILES} profiles.")
        name = clean_name(name)
        if name.casefold() in {k.casefold() for k in self.profiles}:
            raise ValueError(f"There is already a profile called {name}.")
        self.profiles[name] = s
        return name

    def rename(self, old: str, new: str) -> str:
        new = clean_name(new)
        others = {k.casefold() for k in self.profiles if k != old}
        if new.casefold() in others:
            raise ValueError(f"There is already a profile called {new}.")
        self.profiles = {(new if k == old else k): v for k, v in self.profiles.items()}
        if self.active == old:
            self.active = new
        return new

    def delete(self, name: str) -> None:
        if len(self.profiles) == 1:
            raise ValueError("You need at least one profile.")
        del self.profiles[name]
        if self.active == name:
            self.active = self.names()[0]

    def to_json(self) -> dict:
        return {"schema": SCHEMA, "active": self.active,
                "app": to_dict(self.app, APP_FIELDS),
                "profiles": {name: to_dict(s, PROFILE_FIELDS) for name, s in self.profiles.items()}}


def store_from_dict(raw, legacy_scale: float = 1.0) -> Store:
    if not isinstance(raw, dict):
        return Store()
    if raw.get("schema") != SCHEMA or not isinstance(raw.get("profiles"), dict):
        # Version 1 and 2 files held a single flat setup.
        s = from_dict(raw, legacy_scale)
        return Store(app=s, profiles={DEFAULT_PROFILE: s}, active=DEFAULT_PROFILE)
    app = from_dict({**_dict(raw.get("app")), "schema": SCHEMA})
    profiles = {}
    for name, data in list(raw["profiles"].items())[:MAX_PROFILES]:
        try:
            name = clean_name(name)
        except ValueError:
            continue
        if name.casefold() not in {k.casefold() for k in profiles}:
            profiles[name] = from_dict({**_dict(data), "schema": SCHEMA})
    if not profiles:
        profiles = {DEFAULT_PROFILE: Settings()}
    active = raw.get("active")
    if active not in profiles:
        active = sorted(profiles, key=str.casefold)[0]
    return Store(app=app, profiles=profiles, active=active)


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def export_profile(name: str, s: Settings) -> dict:
    # Window titles often name the open document, so they stay out of shared files.
    # The window is still found by its program and window class.
    settings = to_dict(replace(s, window_title=""), PROFILE_FIELDS)
    return {EXPORT_KEY: 1, "name": name, "settings": settings}


def import_profile(raw) -> tuple[str, Settings]:
    """Read an exported profile. Raises ValueError if it isn't one."""
    if not isinstance(raw, dict) or raw.get(EXPORT_KEY) != 1 or not isinstance(raw.get("settings"),
                                                                                dict):
        raise ValueError("This file isn't a SteadyClick profile.")
    try:
        name = clean_name(raw.get("name"))
    except ValueError:
        name = "Imported"
    return name, from_dict({**raw["settings"], "schema": SCHEMA})


def import_warnings(s: Settings) -> list[str]:
    """What an imported profile would do that its new owner should agree to first."""
    warnings = []
    if not s.speed_guard:
        warnings.append("turns off the speed cap")
    if s.trigger_button != "Off":
        warnings.append(f"starts clicking when you hold the {s.trigger_button.lower()} mouse button")
    return warnings


def without_warnings(s: Settings) -> Settings:
    return replace(s, speed_guard=True, trigger_button="Off")


# Files ----------------------------------------------------------------------

def app_dir() -> Path:
    """Folder that holds the executable (frozen) or the project (source)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def portable() -> bool:
    return (app_dir() / f"{APP}.portable").exists()


def config_path() -> Path:
    """Portable mode: a SteadyClick.portable file beside the app keeps settings there."""
    if portable():
        return app_dir() / "settings.json"
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(base) / APP / "settings.json"


def read_json(path: Path):
    """Parse a JSON file of reasonable size. Raises OSError or ValueError."""
    with path.open("rb") as file:  # the size is checked on what was actually read
        data = file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("The file is too large.")
    try:
        return json.loads(data.decode("utf-8"))
    except RecursionError:
        raise ValueError("The file is nested too deeply.") from None


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # ASCII output also copes with the malformed characters a window title can contain.
    text = json.dumps(data, indent=2) + "\n"
    # A new, uniquely named file can't overwrite someone else's or follow a planted link.
    handle, name = tempfile.mkstemp(prefix=f"{path.stem}-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="ascii") as file:
            file.write(text)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def load_store(path: Path | None = None, legacy_scale: float = 1.0) -> Store:
    try:
        return store_from_dict(read_json(path or config_path()), legacy_scale)
    except (OSError, ValueError, TypeError):
        return Store()


def save_store(store: Store, path: Path | None = None) -> None:
    write_json(path or config_path(), store.to_json())


def active_advanced_options(s: Settings) -> list[str]:
    """Describe advanced settings that change playback, not merely saved values."""
    sequence = s.position == "Sequence"
    positioned = s.position in ("Fixed", "Sequence")
    checks = (
        (sequence, "sequence"),
        (s.position == "Rest", "rest to click"),
        (not sequence and s.click_type in ("triple", "hold"), "triple clicks" if s.click_type == "triple" else "timed holds"),
        (s.randomize and s.position != "Rest", "random timing"),
        (not sequence and s.burst_count > 1, "bursts"),
        (s.trigger_button != "Off", "start on hold"),
        (s.start_delay_s > 0, "start delay"),
        (s.time_limit_s > 0, "time limit"),
        (positioned and s.spread_px > 0, "position variation"),
        (positioned and s.return_cursor, "cursor return"),
        (positioned and s.spot_guard, "spot check"),
        (s.use_window, "target window"),
        (positioned and s.pause_on_move, "pause on movement"),
        (not s.speed_guard, "speed cap off"),
        (not s.corner_failsafe, "corner stop off"),
    )
    return [label for enabled, label in checks if enabled]


def reset_advanced_options(s: Settings) -> Settings:
    """Return to simple playback while preserving basic choices and saved steps."""
    return replace(s, position=s.position if has_speed(s) else "Cursor",
                   click_type=s.click_type if s.click_type in ("single", "double") else "single",
                   randomize=False, burst_count=1, trigger_button="Off", start_delay_s=0,
                   time_limit_s=0, spread_px=0, return_cursor=False, spot_guard=False,
                   use_window=False,
                   pause_on_move=False, resume_after_s=0, speed_guard=True, corner_failsafe=True)
