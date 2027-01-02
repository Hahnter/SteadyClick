"""Plain-language descriptions of a setup, for the summary line and section headers."""

from __future__ import annotations

from .config import Settings, has_speed, uses_range
from .hotkeys import format_hotkey

KINDS = {"single": "click", "double": "double-click", "triple": "triple-click"}
UNITS = {**KINDS, "hold": "hold"}


def number(value: float, places: int = 2) -> str:
    text = f"{value:.{places}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def plural(count: int, noun: str) -> str:
    return f"{count:,} {noun}{'s' * (count != 1)}"


def unit(s: Settings) -> str:
    """What one repeat is called: a loop, a burst, or a kind of click."""
    if s.position == "Sequence":
        return "loop"
    return "burst" if s.burst_count > 1 else UNITS[s.click_type]


def duration(ms: float) -> str:
    if ms < 1000:
        return f"{number(ms)} ms"
    if ms < 60_000:
        return f"{number(ms / 1000)} sec"
    return f"{number(ms / 60_000)} min"


def action_text(s: Settings) -> str:
    if s.click_type == "hold":
        text = f"Hold the {s.button.lower()} button for {duration(s.hold_ms)}"
    else:
        text = f"{s.button}{'-' if s.click_type == 'single' else ' '}{KINDS[s.click_type]}"
    return f"{text} ×{s.burst_count}" if s.burst_count > 1 else text


def timing_text(s: Settings) -> str:
    if uses_range(s):
        return f"every {duration(s.range_min_ms)} to {duration(s.range_max_ms)}"
    text = f"every {duration(s.interval_ms)}"
    return f"{text} ±{duration(s.variance_ms)}" if s.randomize and s.variance_ms else text


def needs_spot(s: Settings) -> bool:
    """Fixed spot is chosen but 0, 0 (the screen's corner) was never changed."""
    return s.position == "Fixed" and not s.use_window and (s.x, s.y) == (0, 0)


def run_text(s: Settings) -> str:
    """One sentence saying what Start will do."""
    sequence = s.position == "Sequence"
    if sequence and not s.sequence:
        return "This sequence has no steps yet. Add some in Advanced > Position."
    if sequence:
        what = f"play {plural(len(s.sequence), 'step')}"
    else:
        if s.position == "Rest":
            when = f"each time the mouse rests for {duration(s.rest_ms)}"
        else:
            where = "at the cursor" if s.position == "Cursor" else f"at {s.x}, {s.y}"
            when = f"{timing_text(s)} {where}"
        what = f"{action_text(s)} {when}"
    if s.use_window and (s.window_title or s.window_exe):
        title = s.window_title or s.window_exe
        what += f" in {title if len(title) <= 24 else title[:23] + '…'}"
    if needs_spot(s):
        return "Use Pick spot to choose where to click."
    if s.start_delay_s:
        what = f"after {duration(s.start_delay_s * 1000)}, {what[0].lower()}{what[1:]}"
    ends = []
    if s.repeat_count:
        ends.append(plural(s.repeat_count, unit(s)))
    if s.time_limit_s:
        ends.append(duration(s.time_limit_s * 1000))
    end = (f", stopping after {' or '.join(ends)}" if ends
           else f" until you press {format_hotkey(s.toggle_hotkey)}")
    return f"{what[0].upper()}{what[1:]}{end}."


def section_texts(s: Settings) -> dict[str, str]:
    """What each Advanced section is set to, shown while it is collapsed."""
    sequence = s.position == "Sequence"
    click = "Set by each step" if sequence else action_text(s)
    if s.trigger_button != "Off":
        click += f", start on {s.trigger_button.lower()} hold"
    position = {"Cursor": "Follow mouse", "Rest": "Rest to click",
                "Fixed": "No spot chosen" if needs_spot(s) else f"Fixed spot at {s.x}, {s.y}",
                "Sequence": f"Sequence of {plural(len(s.sequence), 'step')}"}[s.position]
    if s.use_window:
        position += ", in target window"
    limits = []
    if s.repeat_count:
        limits.append(plural(s.repeat_count, unit(s)))
    if s.time_limit_s:
        limits.append(duration(s.time_limit_s * 1000))
    if s.start_delay_s:
        limits.append(f"{duration(s.start_delay_s * 1000)} delay")
    safety = (f"Corner stop {'on' if s.corner_failsafe else 'off'}, "
              f"speed cap {'on' if s.speed_guard else 'off'}")
    if s.pause_on_move:
        safety += ", pause on movement"
    return {"Speed": timing_text(s).capitalize() if has_speed(s) else
            "Set by each step" if sequence else f"After a {duration(s.rest_ms)} rest",
            "Click": click, "Position": position,
            "Run limits": ", ".join(limits) or "None", "Safety": safety}
