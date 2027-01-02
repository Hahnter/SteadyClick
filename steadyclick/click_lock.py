"""Click lock: one hotkey press holds a mouse button down, the next lets go."""

from __future__ import annotations


class ClickLock:
    """Runs on the UI thread. `mouse` is the same object the engine uses."""

    def __init__(self, mouse):
        self._mouse = mouse
        self.held: str | None = None

    def press(self, button: str) -> None:
        self.release()
        self._mouse.press(button)
        self.held = button

    def release(self) -> bool:
        """Let go of the button. Returns whether one was held."""
        button, self.held = self.held, None
        if button is None:
            return False
        self._mouse.release(button)
        return True

    def released_by_hand(self, button: str) -> bool:
        """The user clicked the real button, so Windows already let go of it."""
        if button != self.held:
            return False
        self.held = None
        return True

    def at_corner(self) -> bool:
        x, y = self._mouse.position()
        left, top, right, bottom = self._mouse.monitor(x, y)
        return x in (left, right - 1) and y in (top, bottom - 1)
