import time
import unittest

from steadyclick.config import Settings, Step, from_dict, validate
from steadyclick.engine import State
from test_engine import EngineHarness, FakeMouse, quick


class RangeTests(EngineHarness):
    def test_waits_stay_inside_the_range(self):
        engine = self.make()
        engine.start(quick(randomize=True, random_mode="range", range_min_ms=20, range_max_ms=40,
                           repeat_count=15))
        done = self.wait_for("finished")
        self.assertTrue(20 <= done["mean_interval_ms"] <= 42, done["mean_interval_ms"])

    def test_range_is_ignored_for_sequences(self):
        engine = self.make()
        engine.start(quick(randomize=True, random_mode="range", range_min_ms=5000,
                           range_max_ms=6000, position="Sequence",
                           sequence=(Step(1, 1, delay_ms=5), Step(2, 2, delay_ms=5)),
                           repeat_count=2))
        self.assertEqual(self.wait_for("finished", timeout=2)["loops"], 2)

    def test_validation(self):
        validate(Settings(range_min_ms=50, range_max_ms=50))
        with self.assertRaises(ValueError):
            validate(Settings(range_min_ms=200, range_max_ms=100))
        s = from_dict({"schema": 3, "range_min_ms": 900, "range_max_ms": 100})
        self.assertLessEqual(s.range_min_ms, s.range_max_ms)


class HotkeyFieldTests(unittest.TestCase):
    def test_all_four_hotkeys_must_differ(self):
        validate(Settings(start_hotkey="ctrl+f6", stop_hotkey="ctrl+f7"))
        for clash in ("f6", "f7"):
            with self.subTest(clash=clash), self.assertRaises(ValueError):
                validate(Settings(start_hotkey=clash))
        with self.assertRaises(ValueError):
            validate(Settings(start_hotkey="f9", stop_hotkey="f9"))


class PauseOnMoveTests(EngineHarness):
    def run_fixed(self, **overrides):
        engine = self.make(FakeMouse(pos=(10, 10)))
        engine.start(quick(position="Fixed", x=500, y=400, interval_ms=20.0, pause_on_move=True,
                           **overrides))
        time.sleep(0.1)
        return engine

    def test_user_movement_pauses_and_resume_continues(self):
        engine = self.run_fixed()
        self.mouse.pos = (800, 600)  # the user grabs the mouse
        paused = self.wait_for("state", state=State.PAUSED)
        self.assertTrue(paused["by_mouse"])
        frozen = len(self.mouse.presses())
        time.sleep(0.2)
        self.assertEqual(len(self.mouse.presses()), frozen)
        engine.resume()
        self.wait_for("state", state=State.RUNNING)
        time.sleep(0.1)
        self.assertGreater(len(self.mouse.presses()), frozen)

    def test_resumes_by_itself_once_the_mouse_rests(self):
        self.run_fixed(resume_after_s=1)
        self.mouse.pos = (800, 600)
        self.wait_for("state", state=State.PAUSED)
        began = time.monotonic()
        self.wait_for("state", timeout=3, state=State.RUNNING)
        self.assertGreaterEqual(time.monotonic() - began, 0.9)

    def test_our_own_moves_do_not_pause(self):
        engine = self.make(FakeMouse(pos=(10, 10)))
        engine.start(quick(position="Sequence", pause_on_move=True, repeat_count=3,
                           sequence=(Step(100, 100, delay_ms=5), Step(900, 700, delay_ms=5))))
        self.assertEqual(self.wait_for("finished")["loops"], 3)

    def test_return_cursor_still_detects_the_user(self):
        self.run_fixed(return_cursor=True)
        self.mouse.pos = (300, 300)
        self.assertTrue(self.wait_for("state", state=State.PAUSED)["by_mouse"])

    def test_follow_mouse_mode_ignores_movement(self):
        engine = self.make()
        engine.start(quick(pause_on_move=True, repeat_count=5, interval_ms=20.0))
        time.sleep(0.03)
        self.mouse.pos = (700, 700)
        self.assertEqual(self.wait_for("finished")["clicks"], 5)


if __name__ == "__main__":
    unittest.main()
