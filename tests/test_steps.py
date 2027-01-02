"""Repeats, scrolling, drags and the spot check."""

import time
import unittest

from steadyclick.config import (Settings, Step, active_advanced_options, check_step, from_dict,
                                reset_advanced_options, to_dict)
from steadyclick.engine import LOOK_PATIENCE_S, looks_different, step_duration_ms
from steadyclick.recorder import StepBuilder
from test_engine import EngineHarness, FakeMouse, quick

GRAY, RED = bytes((90, 90, 90, 0)) * 225, bytes((0, 0, 200, 0)) * 225


def sequence(*steps, **overrides):
    return quick(**{"position": "Sequence", "sequence": steps, "repeat_count": 1, **overrides})


class StepTests(EngineHarness):
    def test_a_step_repeats_before_the_next_one(self):
        engine = self.make()
        engine.start(sequence(Step(1, 1, delay_ms=1, repeat=3), Step(2, 2, delay_ms=1),
                              repeat_count=2))
        done = self.wait_for("finished")
        self.assertEqual([p[2] for p in self.mouse.presses()],
                         [(1, 1)] * 3 + [(2, 2)] + [(1, 1)] * 3 + [(2, 2)])
        self.assertEqual((done["reason"], done["clicks"]), ("Finished", 8))

    def test_scrolls_both_ways_at_the_spot_without_clicking(self):
        engine = self.make()
        engine.start(sequence(Step(5, 6, click_type="scroll_down", amount=2, delay_ms=1),
                              Step(7, 8, click_type="scroll_up", amount=1, delay_ms=1)))
        self.assertEqual(self.wait_for("finished")["clicks"], 0)
        self.assertEqual([e for e in self.mouse.log if e[0] == "scroll"],
                         [("scroll", -1, (5, 6))] * 2 + [("scroll", 1, (7, 8))])

    def test_drag_presses_at_the_start_and_lets_go_at_the_end(self):
        engine = self.make()
        engine.start(sequence(Step(10, 10, click_type="drag", hold_ms=60, to_x=110, to_y=60)))
        self.wait_for("finished", reason="Finished")
        log = self.mouse.log
        self.assertEqual(log[0], ("move", 10, 10))
        self.assertEqual(log[1], ("press", "Left", (10, 10)))
        self.assertEqual(log[-1], ("release", "Left", (110, 60)))
        self.assertGreater(len(log), 5, "the mouse jumped instead of dragging")

    def test_drag_moves_with_the_target_window(self):
        engine = self.make()
        engine.start(sequence(Step(10, 10, click_type="drag", hold_ms=20, to_x=50, to_y=20),
                              use_window=True, window_exe="a.exe"))
        self.wait_for("finished", reason="Finished")
        self.assertEqual(self.mouse.log[-1], ("release", "Left", (1050, 520)))

    def test_stopping_mid_drag_lets_go(self):
        engine = self.make()
        engine.start(sequence(Step(10, 10, click_type="drag", hold_ms=5000, to_x=900, to_y=60)))
        end = time.monotonic() + 2
        while not self.mouse.down and time.monotonic() < end:
            time.sleep(0.005)
        engine.stop()
        self.wait_for("finished", reason="Stopped")
        self.assertEqual(self.mouse.down, set())


class LookingMouse(FakeMouse):
    def __init__(self):
        super().__init__()
        self.colors = {}
        self.change_after = None  # clicks before the spot turns red

    def look(self, x, y):
        changed = self.change_after is not None and len(self.presses()) >= self.change_after
        return RED if changed else self.colors.get((x, y), GRAY)


class SpotGuardTests(EngineHarness):
    def setUp(self):
        self.make(LookingMouse())

    def test_stops_before_clicking_a_changed_spot(self):
        self.mouse.change_after = 2
        self.engine.start(quick(position="Fixed", x=5, y=5, interval_ms=80.0, spot_guard=True))
        self.wait_for("finished", reason="Stopped: the spot looks different")
        self.assertEqual(len(self.mouse.presses()), 2)

    def test_names_the_step_and_remembers_each_one(self):
        self.mouse.colors = {(1, 1): GRAY, (2, 2): RED}
        steps = (Step(1, 1, delay_ms=60), Step(2, 2, delay_ms=60))
        self.engine.start(sequence(*steps, spot_guard=True, repeat_count=2))
        self.wait_for("finished", reason="Finished")
        self.mouse.change_after = len(self.mouse.presses()) + 2
        self.engine.join(2)
        self.engine.start(sequence(*steps, spot_guard=True, repeat_count=3))
        self.wait_for("finished", reason="Stopped: step 1 looks different")

    def test_waits_out_a_brief_change(self):
        looks = iter([GRAY, RED, RED])
        self.mouse.look = lambda x, y: next(looks, GRAY)
        self.engine.start(quick(position="Fixed", x=5, y=5, interval_ms=80.0, spot_guard=True,
                                repeat_count=3))
        self.wait_for("finished", timeout=LOOK_PATIENCE_S + 3, reason="Finished")

    def test_small_changes_are_ignored(self):
        few = RED[:4 * 50] + GRAY[4 * 50:]
        self.assertFalse(looks_different(GRAY, GRAY))
        self.assertFalse(looks_different(GRAY, few))
        self.assertFalse(looks_different(GRAY, bytes((110, 110, 110, 0)) * 225))
        self.assertTrue(looks_different(GRAY, RED))


class SettingsTests(unittest.TestCase):
    def test_new_steps_survive_saving_and_old_steps_get_defaults(self):
        steps = (Step(1, 2, click_type="drag", to_x=3, to_y=4, repeat=5),
                 Step(click_type="scroll_up", amount=7))
        saved = to_dict(Settings(position="Sequence", sequence=steps, spot_guard=True))
        self.assertEqual(from_dict({**saved, "schema": 3}).sequence, steps)
        old = from_dict({"schema": 3, "sequence": [{"x": 1, "y": 2}]})
        self.assertEqual((old.sequence[0].repeat, old.spot_guard), (1, False))

    def test_bad_steps_are_refused(self):
        for bad in (Step(repeat=0), Step(repeat=1001), Step(amount=101), Step(click_type="type"),
                    Step(to_x=10**6)):
            with self.assertRaises(ValueError):
                check_step(bad)
        self.assertEqual(from_dict({"schema": 3, "click_type": "drag"}).click_type, "single")

    def test_spot_check_is_listed_and_reset(self):
        s = Settings(position="Fixed", spot_guard=True)
        self.assertEqual(active_advanced_options(s), ["spot check"])
        self.assertFalse(reset_advanced_options(s).spot_guard)


class RecordingTests(unittest.TestCase):
    def test_records_drags_in_window_coordinates(self):
        b = StepBuilder(to_local=lambda x, y: (x - 100, y - 100))
        b.press(0.0, 110, 120, "Left")
        b.release(0.8, "Left", 210, 120)
        step = b.steps()[0]
        self.assertEqual((step.click_type, step.x, step.y, step.to_x, step.to_y, step.hold_ms),
                         ("drag", 10, 20, 110, 20, 800))

    def test_joins_quick_scrolling_and_splits_on_direction(self):
        b = StepBuilder()
        for t in (0.0, 0.1, 0.2):
            b.scroll(t, 5, 5, -1)
        b.scroll(0.3, 5, 5, 1)
        b.scroll(2.0, 5, 5, 1)
        steps = b.steps()
        self.assertEqual([(s.click_type, s.amount) for s in steps],
                         [("scroll_down", 3), ("scroll_up", 1), ("scroll_up", 1)])
        self.assertEqual(steps[0].delay_ms, 300 - step_duration_ms(steps[0]))

    def test_a_shaky_click_stays_a_click(self):
        b = StepBuilder()
        b.press(0.0, 10, 10, "Left")
        b.release(0.1, "Left", 14, 12)
        self.assertEqual(b.steps()[0].click_type, "single")
