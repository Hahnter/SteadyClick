import queue
import random
import time
import unittest

from steadyclick.config import Settings, Step
from steadyclick.engine import Engine, State


class FakeMouse:
    def __init__(self, pos=(100, 100), fail_press=False):
        self.pos = pos
        self.log = []
        self.down = set()
        self.fail_press = fail_press
        self.app_rect = None  # where SteadyClick's own window is

    def over_app(self, x, y):
        if self.app_rect is None:
            return False
        left, top, right, bottom = self.app_rect
        return left <= x < right and top <= y < bottom

    def press(self, button):
        if self.fail_press:
            raise OSError("blocked")
        self.down.add(button)
        self.log.append(("press", button, self.pos))

    def release(self, button):
        self.down.discard(button)
        self.log.append(("release", button, self.pos))

    def position(self):
        return self.pos

    def move(self, x, y):
        self.pos = (x, y)
        self.log.append(("move", x, y))

    def screen(self):
        return 0, 0, 1920, 1080

    def monitor(self, x, y):
        return 0, 0, 1920, 1080

    def scroll(self, notches):
        self.log.append(("scroll", notches, self.pos))

    def presses(self):
        return [entry for entry in self.log if entry[0] == "press"]


def quick(**overrides):
    base = dict(interval_ms=5.0, speed_guard=False, corner_failsafe=False)
    base.update(overrides)
    return Settings(**base)


class FakeWindows:
    """One window at client origin (1000, 500) that can come and go."""

    def __init__(self):
        self.open = True
        self.front = True

    def find(self, exe, cls, title):
        return 42 if self.open else None

    def in_front(self, hwnd):
        return self.front

    def contains(self, hwnd, x, y):
        return 1000 <= x < 1800 and 500 <= y < 1000

    def to_screen(self, hwnd, x, y):
        return x + 1000, y + 500


class EngineHarness(unittest.TestCase):
    def make(self, mouse=None, windows=None):
        self.events = queue.Queue()
        self.mouse = mouse or FakeMouse()
        self.windows = windows or FakeWindows()
        self.engine = Engine(lambda kind, run, data: self.events.put((kind, run, data)),
                             mouse=self.mouse, windows=self.windows, rng=random.Random(0),
                             timer=lambda on: None)
        return self.engine

    def tearDown(self):
        if hasattr(self, "engine"):
            self.engine.stop()
            self.assertTrue(self.engine.join(2))
            self.assertEqual(self.mouse.down, set(), "a button was left held down")

    def wait_for(self, kind, timeout=3.0, **match):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                got_kind, _run, data = self.events.get(timeout=0.05)
            except queue.Empty:
                continue
            if got_kind == kind and all(data.get(k) == v for k, v in match.items()):
                return data
        self.fail(f"no {kind} {match} event")


class LifecycleTests(EngineHarness):
    def test_repeat_limit_counts_actions_not_clicks(self):
        for click_type, per_action in (("single", 1), ("double", 2), ("triple", 3)):
            with self.subTest(click_type=click_type):
                engine = self.make()
                engine.start(quick(click_type=click_type, repeat_count=4))
                done = self.wait_for("finished")
                self.assertEqual(done["reason"], "Finished")
                self.assertEqual((done["actions"], done["clicks"]), (4, 4 * per_action))
                self.assertEqual(len(self.mouse.presses()), 4 * per_action)

    def test_stop_during_start_delay_never_clicks(self):
        engine = self.make()
        engine.start(quick(start_delay_s=5))
        self.wait_for("countdown", seconds=5)
        engine.stop()
        self.assertEqual(self.wait_for("finished")["reason"], "Stopped")
        self.assertEqual(self.mouse.presses(), [])

    def test_second_start_is_refused_while_running(self):
        engine = self.make()
        self.assertIsNotNone(engine.start(quick()))
        self.assertIsNone(engine.start(quick()))

    def test_pause_keeps_count_and_resume_continues(self):
        engine = self.make()
        engine.start(quick(interval_ms=10.0))
        time.sleep(0.1)
        engine.pause()
        self.wait_for("state", state=State.PAUSED)
        frozen = len(self.mouse.presses())
        time.sleep(0.15)
        self.assertEqual(len(self.mouse.presses()), frozen)
        engine.resume()
        self.wait_for("state", state=State.RUNNING)
        time.sleep(0.1)
        self.assertGreater(len(self.mouse.presses()), frozen)
        engine.stop()
        self.assertGreaterEqual(self.wait_for("finished")["clicks"], frozen)

    def test_stop_works_while_paused(self):
        engine = self.make()
        engine.start(quick())
        engine.pause()
        self.wait_for("state", state=State.PAUSED)
        engine.stop()
        self.assertEqual(self.wait_for("finished")["reason"], "Stopped")
        self.assertEqual(engine.state, State.IDLE)

    def test_time_limit_ends_run_even_with_long_interval(self):
        engine = self.make()
        began = time.monotonic()
        engine.start(quick(interval_ms=10_000.0, time_limit_s=1))
        done = self.wait_for("finished")
        self.assertEqual(done["reason"], "Time limit reached")
        self.assertEqual(done["actions"], 1)
        self.assertLess(time.monotonic() - began, 1.8)

    def test_measures_speed(self):
        engine = self.make()
        engine.start(quick(interval_ms=20.0, repeat_count=20))
        done = self.wait_for("finished")
        self.assertAlmostEqual(done["mean_interval_ms"], 20.0, delta=5.0)


class ActionTests(EngineHarness):
    def test_hold_releases_after_duration(self):
        engine = self.make()
        engine.start(quick(click_type="hold", hold_ms=60, repeat_count=1, button="Back"))
        self.wait_for("finished")
        kinds = [entry[:2] for entry in self.mouse.log]
        self.assertEqual(kinds, [("press", "Back"), ("release", "Back")])

    def test_stop_during_hold_releases_button(self):
        engine = self.make()
        engine.start(quick(click_type="hold", hold_ms=60_000))
        end = time.monotonic() + 2
        while not self.mouse.down and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(self.mouse.down, {"Left"})
        engine.stop()
        self.wait_for("finished")
        self.assertEqual(self.mouse.down, set())

    def test_fixed_spot_with_return_cursor(self):
        engine = self.make(FakeMouse(pos=(10, 10)))
        engine.start(quick(position="Fixed", x=500, y=400, return_cursor=True, repeat_count=2))
        self.wait_for("finished")
        self.assertEqual(self.mouse.pos, (10, 10))
        self.assertTrue(all(entry[2] == (500, 400) for entry in self.mouse.presses()))

    def test_spread_stays_on_screen(self):
        engine = self.make()
        engine.start(quick(position="Fixed", x=0, y=1079, spread_px=8, repeat_count=50))
        self.wait_for("finished")
        for _kind, _button, (x, y) in self.mouse.presses():
            self.assertTrue(0 <= x <= 8 and 1071 <= y <= 1079, (x, y))

    def test_input_error_ends_run_with_reason(self):
        engine = self.make(FakeMouse(fail_press=True))
        engine.start(quick())
        self.assertTrue(self.wait_for("finished")["reason"].startswith("Error"))


class BurstAndSequenceTests(EngineHarness):
    def test_burst_repeats_each_action(self):
        engine = self.make()
        engine.start(quick(burst_count=3, burst_gap_ms=5, click_type="double", repeat_count=2))
        done = self.wait_for("finished")
        self.assertEqual((done["loops"], done["clicks"]), (2, 12))

    def test_sequence_plays_steps_in_order_and_counts_loops(self):
        steps = (Step(10, 10, delay_ms=5), Step(20, 20, "Right", "double", delay_ms=5),
                 Step(30, 30, "Middle", "hold", hold_ms=20, delay_ms=5))
        engine = self.make()
        engine.start(quick(position="Sequence", sequence=steps, repeat_count=2))
        done = self.wait_for("finished")
        self.assertEqual(done["loops"], 2)
        presses = [(button, pos) for _kind, button, pos in self.mouse.presses()]
        one_loop = [("Left", (10, 10)), ("Right", (20, 20)), ("Right", (20, 20)),
                    ("Middle", (30, 30))]
        self.assertEqual(presses, one_loop * 2)

    def test_sequence_waits_follow_each_step(self):
        steps = (Step(1, 1, delay_ms=150), Step(2, 2, delay_ms=0))
        engine = self.make()
        began = time.monotonic()
        engine.start(quick(position="Sequence", sequence=steps, repeat_count=1))
        self.wait_for("finished")
        self.assertGreaterEqual(time.monotonic() - began, 0.14)

    def test_empty_sequence_stops_with_reason(self):
        engine = self.make()
        engine.start(quick(position="Sequence", sequence=()))
        self.assertIn("no steps", self.wait_for("finished")["reason"])


class WindowTests(EngineHarness):
    def window(self, **overrides):
        return quick(use_window=True, window_exe="app.exe", window_title="App", **overrides)

    def test_points_are_relative_to_the_window(self):
        engine = self.make()
        engine.start(self.window(position="Fixed", x=5, y=7, repeat_count=1))
        self.wait_for("finished")
        self.assertEqual(self.mouse.presses()[0][2], (1005, 507))

    def test_waits_while_window_is_behind_then_continues(self):
        engine = self.make()
        self.windows.front = False
        self.mouse.pos = (1100, 600)
        engine.start(self.window(repeat_count=3))
        self.assertEqual(self.wait_for("state", state=State.BLOCKED)["window"], "App")
        time.sleep(0.15)
        self.assertEqual(self.mouse.presses(), [])
        self.windows.front = True
        self.assertEqual(self.wait_for("finished")["clicks"], 3)

    def test_focus_guard_off_clicks_anyway(self):
        engine = self.make()
        self.windows.front = False
        self.mouse.pos = (1100, 600)
        engine.start(self.window(focus_guard=False, repeat_count=2))
        self.assertEqual(self.wait_for("finished")["clicks"], 2)

    def test_closed_window_stops_the_run(self):
        engine = self.make()
        self.windows.open = False
        engine.start(self.window())
        self.assertIn("isn't open", self.wait_for("finished")["reason"])
        self.assertEqual(self.mouse.presses(), [])


class SafetyTests(EngineHarness):
    def test_corner_failsafe_stops_before_clicking(self):
        engine = self.make(FakeMouse(pos=(1919, 0)))
        engine.start(quick(corner_failsafe=True))
        self.assertIn("corner", self.wait_for("finished")["reason"])
        self.assertEqual(self.mouse.presses(), [])

    def test_corner_failsafe_trips_during_a_long_wait(self):
        engine = self.make()
        engine.start(quick(corner_failsafe=True, interval_ms=60_000.0))
        time.sleep(0.1)
        self.mouse.pos = (0, 1079)
        self.assertIn("corner", self.wait_for("finished", timeout=1.0)["reason"])

    def test_failsafe_ignores_a_fixed_spot_in_a_corner(self):
        engine = self.make()
        engine.start(quick(corner_failsafe=True, position="Fixed", x=0, y=0, repeat_count=3))
        self.assertEqual(self.wait_for("finished")["clicks"], 3)

    def test_speed_guard_floors_the_interval(self):
        engine = self.make()
        engine.start(quick(interval_ms=1.0, speed_guard=True, repeat_count=11))
        done = self.wait_for("finished")
        self.assertGreaterEqual(done["mean_interval_ms"], 9.5)


if __name__ == "__main__":
    unittest.main()
