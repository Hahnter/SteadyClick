"""Records mouse clicks into sequence steps.

Only mouse buttons are recorded, never the keyboard. Clicks injected by
software (including SteadyClick itself) and clicks on SteadyClick's own
windows are skipped.
"""

from __future__ import annotations

import math
import threading
import time
from typing import Callable

from .config import MAX_STEPS, Step
from .engine import step_duration_ms

HOLD_MS = 400  # a press longer than this is recorded as a hold
MULTI_GAP_MS = 350  # presses closer than this at one spot form a double/triple click
MULTI_DISTANCE_PX = 4
FINAL_DELAY_MS = 500


class StepBuilder:
    """Turns raw press/release events into Steps. No I/O, easy to test."""

    def __init__(self, to_local: Callable[[int, int], tuple[int, int]] | None = None):
        self._to_local = to_local
        self._clicks: list[list] = []  # [down_t, up_t, x, y, button]
        self._down: dict[str, list] = {}

    def press(self, t: float, x: int, y: int, button: str) -> None:
        if len(self._clicks) >= MAX_STEPS * 3:
            return
        click = [t, None, x, y, button]
        self._down[button] = click
        self._clicks.append(click)

    def release(self, t: float, button: str) -> None:
        click = self._down.pop(button, None)
        if click is not None:
            click[1] = t

    def steps(self, final_delay_ms: int = FINAL_DELAY_MS) -> list[Step]:
        groups: list[dict] = []
        for down, up, x, y, button in self._clicks:
            held_ms = ((up if up is not None else down) - down) * 1000.0
            last = groups[-1] if groups else None
            if (last and last["type"] != "hold" and held_ms < HOLD_MS and last["count"] < 3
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
            kind = "hold" if g["type"] == "hold" else ("single", "double", "triple")[g["count"] - 1]
            x, y = self._to_local(g["x"], g["y"]) if self._to_local else (g["x"], g["y"])
            step = Step(x, y, g["button"], kind, g["hold_ms"] if kind == "hold" else 100, 0)
            if i + 1 < len(groups):
                gap = (groups[i + 1]["start"] - g["start"]) * 1000.0 - step_duration_ms(step)
                delay = min(3_600_000, max(0, round(gap)))
            else:
                delay = final_delay_ms
            steps.append(Step(step.x, step.y, step.button, step.click_type, step.hold_ms, delay))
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
        self._listener = mouse.Listener(on_click=self._on_click)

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
                self._builder.release(t, name)
