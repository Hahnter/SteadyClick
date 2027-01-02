"""The click engine. It runs on its own thread and knows nothing about Tkinter.

Commands (start, stop, pause, resume) are safe to call from any thread.
Progress comes back through the `emit(kind, run_id, data)` callback, which
runs on the engine thread:

    "state"      {"state": State} (BLOCKED also carries {"window": title}
                 or {"over_app": True})
    "countdown"  {"seconds": int}
    "rest"       {"fraction": 0..1 or None, "point": (x, y)} (Rest mode only)
    "progress"   RunStats.snapshot()
    "finished"   RunStats.snapshot() plus {"reason": str}

A run repeats a plan. In Cursor and Fixed mode the plan is one click spaced
by the Speed interval; in Sequence mode it's the list of steps, each with
its own wait and repeat count. In Rest mode each click waits for the mouse to move and then
stay still instead. The repeat limit counts trips through the plan.

Every mouse button the engine presses is released on every exit path.
"""

from __future__ import annotations

from enum import Enum
import random
import threading
import time
from typing import Callable

from . import winapi
from .config import (Settings, Step, effective_min_interval_ms, has_speed, target_interval_ms,
                     uses_range)
from .timing import RunStats, Scheduler, sample_interval_ms

MULTI_CLICK_GAP_S = 0.05
PROGRESS_EVERY_S = 0.1
FAILSAFE_POLL_S = 0.05
WINDOW_POLL_S = 0.1
REST_POLL_S = 0.03
SCROLL_GAP_S = 0.03
DRAG_END_S = 0.05  # keep still before letting go, so the program sees where the drag ends
LOOK_SETTLE_S = 0.15  # let a button light up under the cursor before remembering it
LOOK_EVERY_S = 0.05
LOOK_PATIENCE_S = 0.5  # how long a spot may look different, e.g. while it still shows a press
MOVE_TOLERANCE_PX = 3  # cursor drift smaller than this isn't treated as the user taking over
# Windows honours short waits closely but can overshoot long ones by 10 ms or
# more, so every wait is cut into slices no longer than this.
WAIT_SLICE_S = 0.008
# Why a run ended, as shown to the user.
FINISHED, TIME_UP, STOPPED = "Finished", "Time limit reached", "Stopped"
CORNER_STOP = "Stopped: the mouse reached a screen corner"
RELEASE_STOP = "Stopped: you released the mouse button"
USER_STOPS = (STOPPED, CORNER_STOP, RELEASE_STOP)  # the user already knows about these
CLICKS = {"single": 1, "double": 2, "triple": 3, "hold": 1}
SCROLLS = {"scroll_down": -1, "scroll_up": 1}


def looks_different(before: bytes, now: bytes) -> bool:
    """Whether over a quarter of the pixels changed color clearly."""
    changed = sum(max(abs(a - b) for a, b in zip(before[i:i + 3], now[i:i + 3])) > 32
                  for i in range(0, len(before), 4))
    return before != now and changed * 16 > len(before)


class State(str, Enum):
    IDLE = "idle"
    WAITING = "waiting"
    RUNNING = "running"
    PAUSED = "paused"  # carries {"by_mouse": True, "resume_after_s": n} when the user took over
    BLOCKED = "blocked"  # waiting for the target window, or for the cursor to leave our own


class _Stop(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def step_duration_ms(step: Step, burst_count: int = 1, burst_gap_ms: int = 0) -> float:
    """How long one action takes to perform, not counting the wait after it."""
    if step.click_type in SCROLLS:
        return (step.amount - 1) * SCROLL_GAP_S * 1000
    if step.click_type == "drag":
        return step.hold_ms + DRAG_END_S * 1000
    one = step.hold_ms if step.click_type == "hold" else (CLICKS[step.click_type] - 1) * \
        MULTI_CLICK_GAP_S * 1000
    return one * burst_count + burst_gap_ms * (burst_count - 1)


class _Run:
    """Mutable state for one run, shared by the worker's helpers."""

    def __init__(self, run_id: int, s: Settings):
        self.id = run_id
        self.s = s
        self.stats = RunStats(target_interval_ms(s) if has_speed(s) else None)
        # Pausing when the user moves the mouse only makes sense when we steer it.
        self.watch_moves = s.pause_on_move and s.position in ("Fixed", "Sequence")
        self.held: set[str] = set()
        self.paused_s = 0.0  # time excluded from the time limit
        self.scheduler: Scheduler | None = None
        self.limit_at = None
        self.started: float | None = None
        self.last_press: float | None = None
        self.step_index = 0
        self.spot: tuple[int, int] | None = None  # the step's spot, before any variation
        self.looks: dict[int, bytes] = {}  # how each step's spot looked on the first visit
        self.looked_at: dict[int, float] = {}
        self.blocked: dict = {}  # why the run is BLOCKED, repeated after a pause


class Engine:
    def __init__(self, emit: Callable[[str, int, dict], None], mouse=None, windows=None,
                 clock: Callable[[], float] = time.perf_counter, rng: random.Random | None = None,
                 timer: Callable[[bool], None] = winapi.high_resolution_timer):
        self._emit = emit
        self._mouse = mouse or winapi.WindowsMouse()
        self._windows = windows or winapi.WindowFinder()
        self._clock = clock
        self._rng = rng or random.Random()
        self._timer = timer
        self._cond = threading.Condition()
        self._thread: threading.Thread | None = None
        self._state = State.IDLE
        self._run_id = 0
        self._paused = False
        self._stop_reason: str | None = None
        self._placed: tuple[int, int] | None = None  # where we last put the cursor
        self._expected: tuple[int, int] | None = None  # where the cursor should be if untouched
        self._paused_by_mouse = False

    # Commands -----------------------------------------------------------

    @property
    def state(self) -> State:
        return self._state

    @property
    def run_id(self) -> int:
        return self._run_id

    def start(self, settings: Settings) -> int | None:
        """Begin a run. Returns its id, or None if a run is still active."""
        with self._cond:
            if self._thread is not None and self._thread.is_alive():
                return None
            self._run_id += 1
            self._paused = False
            self._stop_reason = None
            self._placed = None
            self._expected = None
            self._paused_by_mouse = False
            self._state = State.WAITING if settings.start_delay_s else State.RUNNING
            run = _Run(self._run_id, settings)
            self._thread = threading.Thread(target=self._run, args=(run,),
                                            name="SteadyClickEngine", daemon=True)
            self._thread.start()
        return run.id

    def stop(self, reason: str = STOPPED) -> None:
        with self._cond:
            if self._stop_reason is None:
                self._stop_reason = reason
            self._cond.notify_all()

    def pause(self) -> None:
        with self._cond:
            if self._state in (State.WAITING, State.RUNNING, State.BLOCKED):
                self._paused = True
                self._cond.notify_all()

    def resume(self) -> None:
        with self._cond:
            self._paused = False
            self._paused_by_mouse = False
            self._cond.notify_all()

    def toggle_pause(self) -> None:
        with self._cond:
            paused = self._paused
        self.resume() if paused else self.pause()

    def join(self, timeout: float | None = None) -> bool:
        thread = self._thread
        if thread is not None:
            thread.join(timeout)
            return not thread.is_alive()
        return True

    # Worker -------------------------------------------------------------

    def _set_state(self, run: _Run, state: State, **extra) -> None:
        self._state = state
        self._emit("state", run.id, {"state": state, **extra})

    def _plan(self, s: Settings) -> list[Step]:
        if s.position == "Sequence":
            return list(s.sequence)
        return [Step(s.x, s.y, s.button, s.click_type, s.hold_ms, 0)]

    def _run(self, run: _Run) -> None:
        s, stats = run.s, run.stats
        reason = FINISHED
        self._timer(True)
        try:
            plan = self._plan(s)
            if not plan:
                raise _Stop("The sequence has no steps")
            stats.steps = len(plan)
            self._emit("state", run.id, {"state": self._state})
            if s.start_delay_s:
                begin = self._clock()
                for remaining in range(s.start_delay_s, 0, -1):
                    self._emit("countdown", run.id, {"seconds": remaining})
                    tick = begin + (s.start_delay_s - remaining + 1)
                    self._sleep(run, lambda: tick + run.paused_s, State.WAITING)
                self._set_state(run, State.RUNNING)

            run.paused_s = 0.0
            if run.watch_moves:
                self._expected = self._mouse.position()
            min_ms = effective_min_interval_ms(s)
            sequence = s.position == "Sequence"
            burst = 1 if sequence else s.burst_count
            started = run.started = self._clock()
            run.scheduler = scheduler = Scheduler(started)
            limit_at = (lambda: started + run.paused_s + s.time_limit_s) if s.time_limit_s else None
            run.limit_at = limit_at
            last_progress = 0.0
            index = done = 0  # the step, and how often it has been repeated
            while True:
                if limit_at:
                    target = lambda: min(scheduler.deadline, limit_at())
                else:
                    target = lambda: scheduler.deadline
                if s.position == "Rest":
                    self._wait_for_rest(run)
                    scheduler.deadline = self._clock()
                    stats.break_chain()
                else:
                    self._sleep(run, target, State.RUNNING)
                if limit_at and self._clock() >= limit_at():
                    reason = TIME_UP
                    break
                self._check_failsafe(s)
                if self._check_user_moved(run):
                    continue  # paused; the next _sleep waits for resume
                step = plan[index]
                run.step_index = index
                point = self._resolve(run, step)
                now = self._clock()
                stats.active_s = now - started - run.paused_s
                stats.record(now, scheduler.deadline)
                self._act(run, step, point, burst)
                done += 1
                if done >= step.repeat:
                    index, done = index + 1, 0
                if index == len(plan):
                    index = 0
                    stats.loops += 1
                    if s.repeat_count and stats.loops >= s.repeat_count:
                        break
                stats.step = index + 1
                now = self._clock()
                if now - last_progress >= PROGRESS_EVERY_S:
                    last_progress = now
                    stats.active_s = now - started - run.paused_s
                    self._emit("progress", run.id, stats.snapshot())
                if sequence:
                    wait = step.delay_ms + step_duration_ms(step)
                else:
                    wait = s.interval_ms
                if uses_range(s):
                    interval = max(min_ms, self._rng.uniform(s.range_min_ms, s.range_max_ms))
                else:
                    variance = s.variance_ms if s.randomize else 0
                    interval = sample_interval_ms(wait, variance, min_ms, self._rng)
                scheduler.next(interval / 1000.0, now)
        except _Stop as stop:
            reason = stop.reason
        except OSError as exc:
            reason = f"Error: {exc}"
        finally:
            for button in list(run.held):
                try:
                    self._mouse.release(button)
                except OSError:
                    pass
            if run.started is not None:
                stats.active_s = max(0.0, self._clock() - run.started - run.paused_s)
            self._timer(False)
            with self._cond:
                self._state = State.IDLE
                self._paused = False
            self._emit("finished", run.id, {**stats.snapshot(), "reason": reason})

    def _sleep(self, run: _Run, until, resume_state: State) -> None:
        """Wait until `until()` (re-read each wake). Pausing extends the wait."""
        poll = FAILSAFE_POLL_S if run.s.corner_failsafe or run.watch_moves else None
        last_poll = self._clock()
        with self._cond:
            while True:
                if self._stop_reason:
                    raise _Stop(self._stop_reason)
                if self._paused:
                    paused_at = self._clock()
                    by_mouse = self._paused_by_mouse
                    extra = ({"by_mouse": True, "resume_after_s": run.s.resume_after_s}
                             if by_mouse else {})
                    self._set_state(run, State.PAUSED, **extra)
                    run.stats.break_chain()
                    if by_mouse and run.s.resume_after_s:
                        self._wait_for_still_mouse(run.s.resume_after_s)
                    while self._paused and not self._stop_reason:
                        self._cond.wait()
                    if run.watch_moves:
                        self._expected = self._mouse.position()
                    gap = self._clock() - paused_at
                    run.paused_s += gap
                    if run.scheduler:
                        run.scheduler.shift(gap)
                    if not self._stop_reason:
                        self._set_state(run, resume_state,
                                        **(run.blocked if resume_state is State.BLOCKED else {}))
                    continue
                remaining = until() - self._clock()
                if remaining <= 0:
                    return
                self._cond.wait(min(remaining, WAIT_SLICE_S))
                if poll and self._clock() - last_poll >= poll:
                    last_poll = self._clock()
                    self._cond.release()
                    try:
                        self._check_failsafe(run.s)
                        self._check_user_moved(run)
                    finally:
                        self._cond.acquire()

    def _wait_for_rest(self, run: _Run) -> None:
        """Return once the mouse has moved and then stayed still, or time is up.

        Requiring a move first means one rest gives one click, and that Start,
        Pause and Resume aren't clicked again while the mouse is still on them.
        """
        s = run.s
        anchor, since, moved = self._mouse.position(), self._clock(), False
        paused_s = run.paused_s
        try:
            while True:
                check_at = self._clock() + REST_POLL_S
                self._sleep(run, lambda: check_at, State.RUNNING)
                now, pos = self._clock(), self._mouse.position()
                if run.limit_at and now >= run.limit_at():
                    return
                if run.paused_s != paused_s or not self._can_rest(s, pos):
                    anchor, since, moved, paused_s = pos, now, False, run.paused_s
                    self._emit("rest", run.id, {"fraction": None, "point": pos})
                    continue
                if max(abs(pos[0] - anchor[0]), abs(pos[1] - anchor[1])) > s.rest_px:
                    anchor, since, moved = pos, now, True
                if moved:
                    done = (now - since) * 1000.0 / s.rest_ms
                    if done >= 1:
                        return
                    self._emit("rest", run.id, {"fraction": done, "point": pos})
        finally:
            self._emit("rest", run.id, {"fraction": None, "point": anchor})

    def _can_rest(self, s: Settings, pos: tuple[int, int]) -> bool:
        """With a target window, resting anywhere else does nothing."""
        if not s.use_window:
            return True
        hwnd = self._find_window(s)
        return ((not s.focus_guard or self._windows.in_front(hwnd))
                and self._windows.contains(hwnd, *pos))

    def _check_user_moved(self, run: _Run) -> bool:
        """Pause if the cursor isn't where we left it. Returns True when it paused."""
        if not run.watch_moves or self._expected is None:
            return False
        x, y = self._mouse.position()
        ex, ey = self._expected
        if max(abs(x - ex), abs(y - ey)) <= MOVE_TOLERANCE_PX:
            return False
        with self._cond:
            if not self._paused:
                self._paused = True
                self._paused_by_mouse = True
                self._cond.notify_all()
        return True

    def _wait_for_still_mouse(self, still_s: float) -> None:
        """Called with the lock held while paused: resume once the mouse rests for still_s."""
        last = self._mouse.position()
        still_since = self._clock()
        while self._paused and self._paused_by_mouse and not self._stop_reason:
            self._cond.wait(WINDOW_POLL_S)
            pos = self._mouse.position()
            if pos != last:
                last, still_since = pos, self._clock()
            elif self._clock() - still_since >= still_s:
                self._paused = False
                self._paused_by_mouse = False

    def _hold(self, run: _Run, seconds: float) -> None:
        """Wait within an action, checking Stop, time limits and screen corners."""
        end = self._clock() + seconds
        while True:
            with self._cond:
                if self._stop_reason:
                    raise _Stop(self._stop_reason)
                if run.limit_at and self._clock() >= run.limit_at():
                    raise _Stop(TIME_UP)
            self._check_failsafe(run.s)
            if run.s.use_window:
                self._check_target(run)
            remaining = end - self._clock()
            if remaining <= 0:
                return
            with self._cond:
                self._cond.wait(min(remaining, WAIT_SLICE_S))

    def _check_target(self, run: _Run) -> None:
        hwnd = self._find_window(run.s)
        if run.s.focus_guard and not self._windows.in_front(hwnd):
            raise _Stop("Stopped: the target window lost focus")
        if not self._windows.contains(hwnd, *self._mouse.position()):
            raise _Stop("Stopped: the mouse is outside the target window")

    def _before_press(self, run: _Run) -> None:
        # Following the mouse must not click SteadyClick itself: right after Start is
        # clicked, the cursor is still on the button that now says Stop.
        if run.s.position == "Cursor" and not run.s.use_window and self._over_app():
            self._block(run, {"over_app": True}, lambda: not self._over_app())
        if run.s.speed_guard and run.last_press is not None:
            gap = effective_min_interval_ms(run.s) / 1000.0
            self._hold(run, max(0.0, run.last_press + gap - self._clock()))
        self._hold(run, 0.0)
        run.last_press = self._clock()

    def _over_app(self) -> bool:
        return self._mouse.over_app(*self._mouse.position())

    def _check_failsafe(self, s: Settings) -> None:
        if not s.corner_failsafe:
            return
        x, y = self._mouse.position()
        if (x, y) == self._placed:
            return  # the cursor is where we put it, not where the user moved it
        left, top, right, bottom = self._mouse.monitor(x, y)
        if x in (left, right - 1) and y in (top, bottom - 1):
            self.stop(CORNER_STOP)
            raise _Stop(CORNER_STOP)

    def _find_window(self, s: Settings):
        hwnd = self._windows.find(s.window_exe, s.window_cls, s.window_title)
        if not hwnd:
            raise _Stop(f"Stopped: {s.window_title or s.window_exe} isn't open")
        return hwnd

    def _resolve(self, run: _Run, step: Step) -> tuple[int, int] | None:
        """Screen point for a step, or None to click wherever the mouse is."""
        s = run.s
        hwnd = None
        if s.use_window:
            hwnd = self._find_window(s)
            if s.focus_guard and not self._windows.in_front(hwnd):
                hwnd = self._wait_for_window(run)
        if s.position in ("Cursor", "Rest"):
            return None
        x, y = step.x, step.y
        if hwnd:
            x, y = self._windows.to_screen(hwnd, x, y)
        run.spot = (x, y)
        if s.spread_px:
            left, top, width, height = self._mouse.screen()
            x = min(max(x + self._rng.randint(-s.spread_px, s.spread_px), left), left + width - 1)
            y = min(max(y + self._rng.randint(-s.spread_px, s.spread_px), top), top + height - 1)
        return x, y

    def _wait_for_window(self, run: _Run):
        """Hold off until the target window is in front again."""
        s = run.s
        self._block(run, {"window": s.window_title or s.window_exe},
                    lambda: self._windows.in_front(self._find_window(s)))
        return self._find_window(s)

    def _block(self, run: _Run, why: dict, ready: Callable[[], bool]) -> None:
        """Hold off until ready() is true. Counts as paused time."""
        blocked_at, paused_before = self._clock(), run.paused_s
        run.blocked = why
        self._set_state(run, State.BLOCKED, **why)
        run.stats.break_chain()
        while True:
            check_at = self._clock() + WINDOW_POLL_S
            self._sleep(run, lambda: check_at, State.BLOCKED)
            if ready():
                break
        run.paused_s += self._clock() - blocked_at - (run.paused_s - paused_before)
        run.scheduler.deadline = self._clock()  # carry on from now, without catch-up clicks
        self._set_state(run, State.RUNNING)

    def _check_look(self, run: _Run) -> None:
        """Stop if the spot no longer looks the way it did on the first visit."""
        index = run.step_index
        first = run.looks.get(index)
        if first is None:
            self._hold(run, LOOK_SETTLE_S)
            run.looks[index] = self._mouse.look(*run.spot)
            run.looked_at[index] = run.scheduler.deadline = self._clock()  # no catch-up clicks
            return
        now = self._clock()
        if now - run.looked_at[index] < LOOK_EVERY_S:
            return
        give_up = now + LOOK_PATIENCE_S
        while looks_different(first, self._mouse.look(*run.spot)):
            if self._clock() >= give_up:
                what = f"step {index + 1}" if run.s.position == "Sequence" else "the spot"
                raise _Stop(f"Stopped: {what} looks different")
            self._hold(run, LOOK_EVERY_S)
            run.scheduler.deadline = self._clock()
        run.looked_at[index] = self._clock()

    def _drag(self, run: _Run, step: Step, start: tuple[int, int]) -> None:
        end = step.to_x, step.to_y
        if run.s.use_window:
            end = self._windows.to_screen(self._find_window(run.s), *end)
        self._before_press(run)
        self._mouse.press(step.button)
        run.held.add(step.button)
        run.stats.clicks += 1
        begin, seconds = self._clock(), step.hold_ms / 1000.0
        fraction = 0.0
        while fraction < 1:
            self._hold(run, WAIT_SLICE_S)
            fraction = min(1.0, (self._clock() - begin) / seconds)
            point = tuple(round(a + (b - a) * fraction) for a, b in zip(start, end))
            self._mouse.move(*point)
            self._placed = self._expected = point
        self._hold(run, DRAG_END_S)
        self._mouse.release(step.button)
        run.held.discard(step.button)

    def _act(self, run: _Run, step: Step, point: tuple[int, int] | None, burst: int) -> None:
        s, held, stats = run.s, run.held, run.stats
        origin = None
        if point is not None:
            if s.return_cursor:
                origin = self._mouse.position()
            self._mouse.move(*point)
            self._placed = self._expected = point
        try:
            if s.spot_guard and point is not None and step.click_type in CLICKS:
                self._check_look(run)
            if step.click_type in SCROLLS:
                for index in range(step.amount):
                    if index:
                        self._hold(run, SCROLL_GAP_S)
                    self._before_press(run)
                    self._mouse.scroll(SCROLLS[step.click_type])
                return
            if step.click_type == "drag":
                self._drag(run, step, point)
                return
            for repeat in range(burst):
                if repeat:
                    self._hold(run, s.burst_gap_ms / 1000.0)
                if step.click_type == "hold":
                    self._before_press(run)
                    self._mouse.press(step.button)
                    held.add(step.button)
                    stats.clicks += 1
                    self._hold(run, step.hold_ms / 1000.0)
                    self._mouse.release(step.button)
                    held.discard(step.button)
                    continue
                for index in range(CLICKS[step.click_type]):
                    if index:
                        self._hold(run, MULTI_CLICK_GAP_S)
                    self._before_press(run)
                    self._mouse.press(step.button)
                    held.add(step.button)
                    self._mouse.release(step.button)
                    held.discard(step.button)
                    stats.clicks += 1
        finally:
            if origin is not None:
                # Release before moving back so a held button never drags.
                for button in list(held):
                    self._mouse.release(button)
                    held.discard(button)
                self._mouse.move(*origin)
                self._placed = None
                self._expected = origin
