"""Physical mouse holds that request one run per press.

The state machine is driven on the UI thread. The listener only queues
physical events; injected clicks must never start or end a hold.
"""

from __future__ import annotations

import time
from typing import Callable


class HoldTrigger:
    def __init__(self):
        self.button = "Off"
        self.delay_ms = 500
        self.pressed_at: float | None = None
        self.consumed = False

    def configure(self, button: str, delay_ms: int) -> bool:
        """Return whether the configuration changed, requiring a run to stop."""
        if (button, delay_ms) == (self.button, self.delay_ms):
            return False
        self.button, self.delay_ms = button, delay_ms
        self.pressed_at = None
        self.consumed = False
        return True

    def event(self, button: str, pressed: bool, when: float, ignored=False) -> bool:
        """Return True when the selected physical hold ends."""
        if self.button == "Off" or button != self.button:
            return False
        if pressed:
            if self.pressed_at is None and not ignored:
                self.pressed_at = when
                self.consumed = False
        else:
            released = self.pressed_at is not None
            self.pressed_at = None
            self.consumed = False
            return released
        return False

    def cancel(self) -> None:
        """Require release and a fresh press after a stop or interrupted hold."""
        if self.pressed_at is not None:
            self.consumed = True

    def due(self, now: float) -> bool:
        if (self.pressed_at is None or self.consumed
                or now - self.pressed_at < self.delay_ms / 1000.0):
            return False
        self.consumed = True
        return True


class MouseHoldListener:
    """Report only real left/right clicks, with a monotonic press timestamp."""

    def __init__(self, on_click: Callable):
        from pynput import mouse

        self._on_click = on_click
        self._listener = mouse.Listener(on_click=self._click)

    def _click(self, x, y, button, pressed, injected=False):
        name = getattr(button, "name", "")
        if injected or name not in ("left", "right"):
            return
        self._on_click(int(x), int(y), name.capitalize(), pressed, time.perf_counter())

    def start(self) -> None:
        self._listener.start()

    def stop(self) -> None:
        self._listener.stop()
