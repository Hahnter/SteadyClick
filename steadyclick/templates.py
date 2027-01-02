"""Ready-made setups offered under + New."""

from __future__ import annotations

from typing import NamedTuple

from .config import Settings


class Template(NamedTuple):
    name: str
    settings: Settings
    prompt: str = ""  # asks the user to click a spot; empty if the setup needs none


TEMPLATES = (
    Template("Click through a list",
             Settings(interval_ms=2000.0, speed_unit="s", position="Fixed", repeat_count=10,
                      spot_guard=True),
             "Click the button to repeat, such as Next. Esc cancels."),
    Template("Turn pages",
             Settings(interval_ms=30_000.0, speed_unit="s", position="Fixed"),
             "Click the button that turns the page. Esc cancels."),
    Template("Test a button",
             Settings(interval_ms=50.0, position="Fixed", repeat_count=1000),
             "Click the button to test. Esc cancels."),
    Template("Rest to click", Settings(position="Rest")),
)
