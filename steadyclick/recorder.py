"""Records clicks, drags and scrolling into sequence steps.

Only the mouse is recorded, never the keyboard. Input injected by
software (including SteadyClick itself) and input on SteadyClick's own
windows are skipped.
"""

from __future__ import annotations

from dataclasses import replace
import math
import threading
import time
from typing import Callable

from .config import MAX_STEPS, Step
from .engine import step_duration_ms

HOLD_MS = 400  # a press longer than this is recorded as a hold
MULTI_GAP_MS = 350  # presses closer than this at one spot form a double/triple click
MULTI_DISTANCE_PX = 4
SCROLL_GAP_MS = 350
MAX_NOTCHES = 100
DRAG_DISTANCE_PX = 10  # let go farther away than this and it was a drag
FINAL_DELAY_MS = 500


class StepBuilder:
    """Turns raw press, release and scroll events into Steps. No I/O, easy to test."""

    def __init__(self, to_local: Callable[[int, int], tuple[int, int]] | None = None):
        self._to_local = to_local
        self._clicks: list[list] = []  # [down_t, up_t, x, y, button, (up_x, up_y), notches]
        self._down: dict[str, list] = {}

    def press(self, t: float, x: int, y: int, button: str) -> None:
        if len(self._clicks) >= MAX_STEPS * 3:
            return
        click = [t, None, x, y, button, (x, y), 0]
        self._down[button] = click
        self._clicks.append(click)

    def release(self, t: float, button: str, x: int | None = None, y: int | None = None) -> None:
        click = self._down.pop(button, None)
        if click is not None:
            click[1] = t
            if x is not None and y is not None:
                click[5] = (x, y)

    def scroll(self, t: float, x: int, y: int, notches: int) -> None:
        """Positive notches scroll up. Quick turns the same way join into one step."""
        last = self._clicks[-1] if self._clicks else None
        if (last and last[6] and (last[6] > 0) == (notches > 0)
                and (t - last[1]) * 1000.0 <= SCROLL_GAP_MS
                and abs(last[6] + notches) <= MAX_NOTCHES
                and math.dist((x, y), last[2:4]) <= DRAG_DISTANCE_PX):
            last[6] += notches
            last[1] = t
        elif notches and len(self._clicks) < MAX_STEPS * 3:
            self._clicks.append([t, t, x, y, "Left", (x, y),
                                 max(-MAX_NOTCHES, min(MAX_NOTCHES, notches))])

    def steps(self, final_delay_ms: int = FINAL_DELAY_MS) -> list[Step]:
        groups: list[dict] = []
        for down, up, x, y, button, end, notches in self._clicks:
            if notches:
                groups.append({"start": down, "x": x, "y": y, "button": button,
                               "type": "scroll_up" if notches > 0 else "scroll_down",
                               "amount": abs(notches)})
                continue
            held_ms = ((up if up is not None else down) - down) * 1000.0
            if math.dist((x, y), end) > DRAG_DISTANCE_PX:
                groups.append({"start": down, "x": x, "y": y, "button": button, "type": "drag",
                               "end": end, "hold_ms": min(60_000, max(1, round(held_ms)))})
                continue
            last = groups[-1] if groups else None
            if (last and last["type"] == "click" and held_ms < HOLD_MS and last["count"] < 3
                    and last["button"] == button
                    and (down - last["last_down"]) * 1000.0 <= MULTI_GAP_MS
                    and math.dist((x, y), (last["x"], last["y"])) <= MULTI_DISTANCE_PX):
                last["count"] += 1
                last["last_down"] = down
                continue
            groups.append({"start": down, "last_down": down, "x": x, "y": y, "button": button,
                           "count": 1, "type": "hold" if held_ms >= HOLD_MS else "click",
                           "hold_ms": min(60_000, max(1, round(held_ms)))})
        steps = []
        for i, g in enumerate(groups[:MAX_STEPS]):
            kind = g["type"]
            if kind == "click":
                kind = ("single", "double", "triple")[g["count"] - 1]
            local = self._to_local or (lambda x, y: (x, y))
            x, y = local(g["x"], g["y"])
            step = Step(x, y, g["button"], kind, g["hold_ms"] if kind in ("hold", "drag") else 100)
            if kind == "drag":
                to_x, to_y = local(*g["end"])
                step = replace(step, to_x=to_x, to_y=to_y)
            elif "amount" in g:
                step = replace(step, amount=g["amount"])
            if i + 1 < len(groups):
                gap = (groups[i + 1]["start"] - g["start"]) * 1000.0 - step_duration_ms(step)
                delay = min(3_600_000, max(0, round(gap)))
            else:
                delay = final_delay_ms
            steps.append(replace(step, delay_ms=delay))
        return steps


_BUTTONS = {"left": "Left", "right": "Right", "middle": "Middle", "x1": "Back", "x2": "Forward"}


class Recorder:
    """Listens to the mouse until stop() is called.

    `ignore(x, y)` decides whether a press belongs to SteadyClick's own
    windows. It runs on the listener thread, so it must not touch Tkinter;
    pass a check over window rectangles captured before recording starts.
    """

    def __init__(self, ignore: Callable[[int, int], bool],
                 to_local: Callable[[int, int], tuple[int, int]] | None = None):
        from pynput import mouse

        self._builder = StepBuilder(to_local)
        self._ignore = ignore
        self._ignored: set[str] = set()
        self._lock = threading.Lock()
        self._listener = mouse.Listener(on_click=self._on_click, on_scroll=self._on_scroll)

    def start(self) -> None:
        self._listener.start()

    def stop(self) -> list[Step]:
        self._listener.stop()
        self._listener.join(1.0)
        with self._lock:
            return self._builder.steps()

    def _on_click(self, x, y, button, pressed, injected=False):
        name = _BUTTONS.get(getattr(button, "name", ""))
        if name is None or injected:
            return
        t = time.perf_counter()
        with self._lock:
            if pressed:
                if self._ignore(int(x), int(y)):
                    self._ignored.add(name)
                    return
                self._builder.press(t, int(x), int(y), name)
            elif name in self._ignored:
                self._ignored.discard(name)
            else:
                self._builder.release(t, name, int(x), int(y))

    def _on_scroll(self, x, y, _dx, dy, injected=False):
        if injected or not dy or self._ignore(int(x), int(y)):
            return
        with self._lock:
            self._builder.scroll(time.perf_counter(), int(x), int(y), int(dy))
