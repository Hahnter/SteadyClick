"""Plain-language descriptions of a setup, for the summary line and section headers."""

from __future__ import annotations

from .config import GUARD_MIN_INTERVAL_MS, Settings, uses_range
from .hotkeys import format_hotkey
from .timing import ms_to_cps

KINDS = {"single": "click", "double": "double-click", "triple": "triple-click"}


def number(value: float, places: int = 2) -> str:
    text = f"{value:.{places}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def plural(count: int, noun: str) -> str:
    return f"{count:,} {noun}{'s' * (count != 1)}"


def duration(ms: float) -> str:
    if ms < 1000:
        return f"{number(ms)} ms"
    if ms < 60_000:
        return f"{number(ms / 1000)} sec"
    return f"{number(ms / 60_000)} min"


def action_text(s: Settings) -> str:
    text = (f"Hold {s.button} for {duration(s.hold_ms)}" if s.click_type == "hold"
            else f"{s.button} {KINDS[s.click_type]}")
    return f"{text} ×{s.burst_count}" if s.burst_count > 1 else text


def timing_text(s: Settings) -> str:
    if uses_range(s):
        return f"every {duration(s.range_min_ms)} to {duration(s.range_max_ms)}"
    text = f"every {duration(s.interval_ms)}"
    return f"{text} ±{duration(s.variance_ms)}" if s.randomize and s.variance_ms else text


def run_text(s: Settings) -> str:
    """One sentence saying what Start will do."""
    sequence = s.position == "Sequence"
    if sequence and not s.sequence:
        return "This sequence has no steps yet. Open Advanced > Position to add some."
    delay = f"After {duration(s.start_delay_s * 1000)}: " if s.start_delay_s else ""
    if sequence:
        what = f"play {plural(len(s.sequence), 'step')}"
        what = what if delay else what.capitalize()
    else:
        where = "at the cursor" if s.position == "Cursor" else f"at {s.x}, {s.y}"
        what = f"{action_text(s)} {timing_text(s)} {where}"
    if s.use_window and (s.window_title or s.window_exe):
        title = s.window_title or s.window_exe
        what += f" in {title if len(title) <= 24 else title[:23] + '…'}"
    ends = []
    if s.repeat_count:
        ends.append(plural(s.repeat_count, "loop" if sequence else "action"))
    if s.time_limit_s:
        ends.append(duration(s.time_limit_s * 1000))
    end = (f"for {' or '.join(ends)}" if ends
           else f"until you press {format_hotkey(s.toggle_hotkey)}")
    return f"{delay}{what}, {end}."


def section_texts(s: Settings) -> dict[str, str]:
    """What each Advanced section is set to, shown while it is collapsed."""
    sequence = s.position == "Sequence"
    click = "Set by each step" if sequence else action_text(s)
    if s.trigger_button != "Off":
        click += f", start on {s.trigger_button.lower()} hold"
    position = {"Cursor": "Follow mouse", "Fixed": f"Fixed at {s.x}, {s.y}",
                "Sequence": f"Sequence, {plural(len(s.sequence), 'step')}"}[s.position]
    if s.use_window:
        position += ", in target window"
    limits = []
    if s.repeat_count:
        limits.append(plural(s.repeat_count, "loop" if sequence else "action"))
    if s.time_limit_s:
        limits.append(duration(s.time_limit_s * 1000))
    if s.start_delay_s:
        limits.append(f"{duration(s.start_delay_s * 1000)} delay")
    cap = f"cap {ms_to_cps(GUARD_MIN_INTERVAL_MS):g}/sec" if s.speed_guard else "cap OFF"
    safety = f"Corners {'on' if s.corner_failsafe else 'OFF'}, {cap}"
    if s.pause_on_move:
        safety += ", pause on move"
    return {"Speed": "Set by each step" if sequence else timing_text(s).capitalize(),
            "Click": click, "Position": position,
            "Run limits": ", ".join(limits) or "None", "Safety": safety}
