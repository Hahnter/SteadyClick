"""Timing: speed conversion, the deadline scheduler, and run statistics.

The scheduler sets each deadline from the previous deadline, not from when
the last click finished, so time spent clicking doesn't add up into drift.
If the run falls far behind (the PC stalled, the thread was starved), it
resets to "now" instead of firing a burst of catch-up clicks.
"""

from __future__ import annotations

from collections import deque
import math
import random


def cps_to_ms(cps: float) -> float:
    if cps <= 0:
        raise ValueError("Clicks per second must be above zero.")
    return 1000.0 / cps


def ms_to_cps(ms: float) -> float:
    if ms <= 0:
        raise ValueError("The interval must be above zero.")
    return 1000.0 / ms


def sample_interval_ms(interval_ms: float, variance_ms: float, min_ms: float,
                       rng: random.Random | None = None) -> float:
    """One interval, randomized by up to +/- variance and never below min_ms."""
    if variance_ms:
        interval_ms += (rng or random).uniform(-variance_ms, variance_ms)
    return max(min_ms, interval_ms)


class Scheduler:
    """Hands out absolute deadlines (in seconds, on any monotonic clock)."""

    def __init__(self, start: float):
        self.deadline = start

    def next(self, interval_s: float, now: float) -> float:
        self.deadline += interval_s
        if now - self.deadline > interval_s:
            self.deadline = now  # too far behind: resync instead of bursting
        return self.deadline

    def shift(self, seconds: float) -> None:
        """Move the schedule later, e.g. by the length of a pause."""
        self.deadline += seconds


class RunStats:
    """Measures what actually happened during a run.

    Times are action start times in seconds. Intervals that span a pause are
    dropped so a pause doesn't look like a slow click.
    """

    WINDOW = 2.0  # seconds of history used for "current" CPS

    def __init__(self, target_interval_ms: float | None):
        self.target_ms = target_interval_ms  # None when intervals vary (sequences)
        self.actions = 0
        self.clicks = 0
        self.loops = 0
        self.step = 1
        self.steps = 1
        self.active_s = 0.0
        self._late_n = 0
        self._late_sum = 0.0
        self.late_max_ms = 0.0
        self._last: float | None = None
        self._recent: deque[float] = deque()
        self._n = 0
        self._mean = 0.0
        self._m2 = 0.0

    def record(self, t: float, planned: float | None = None) -> None:
        """Note that an action started at time t (planned for `planned`).

        Clicks are counted separately.
        """
        self.actions += 1
        if planned is not None:
            late = max(0.0, (t - planned) * 1000.0)
            self._late_n += 1
            self._late_sum += late
            self.late_max_ms = max(self.late_max_ms, late)
        if self._last is not None:
            self._add_interval((t - self._last) * 1000.0)
        self._last = t
        self._recent.append(t)
        while self._recent and t - self._recent[0] > self.WINDOW:
            self._recent.popleft()

    def break_chain(self) -> None:
        """Call on pause: the next interval would include the pause."""
        self._last = None
        self._recent.clear()

    def _add_interval(self, ms: float) -> None:
        self._n += 1
        delta = ms - self._mean
        self._mean += delta / self._n
        self._m2 += delta * (ms - self._mean)

    @property
    def mean_interval_ms(self) -> float | None:
        return self._mean if self._n else None

    @property
    def jitter_ms(self) -> float | None:
        return math.sqrt(self._m2 / (self._n - 1)) if self._n > 1 else None

    @property
    def drift_pct(self) -> float | None:
        if not self._n or not self.target_ms:
            return None
        return (self._mean - self.target_ms) / self.target_ms * 100.0

    @property
    def late_ms(self) -> float | None:
        """Average delay between when actions were due and when they happened."""
        return self._late_sum / self._late_n if self._late_n else None

    @property
    def average_cps(self) -> float | None:
        return 1000.0 / self._mean if self._n and self._mean > 0 else None

    def current_cps(self) -> float | None:
        if len(self._recent) < 2:
            return None
        span = self._recent[-1] - self._recent[0]
        return (len(self._recent) - 1) / span if span > 0 else None

    def snapshot(self) -> dict:
        return {"actions": self.actions, "clicks": self.clicks, "active_s": self.active_s,
                "loops": self.loops, "step": self.step, "steps": self.steps,
                "late_ms": self.late_ms, "late_max_ms": self.late_max_ms,
                "current_cps": self.current_cps(), "average_cps": self.average_cps,
                "mean_interval_ms": self.mean_interval_ms, "jitter_ms": self.jitter_ms,
                "drift_pct": self.drift_pct}
