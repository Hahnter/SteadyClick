import time
import unittest

from steadyclick.click_lock import ClickLock
from steadyclick.config import (Settings, active_advanced_options, reset_advanced_options,
                                to_dict, from_dict, validate)
from steadyclick.summary import run_text, section_texts
from steadyclick.templates import TEMPLATES
from steadyclick.ui.overlays import ring_corner
import test_engine
from test_engine import FakeMouse, quick


class RestTests(test_engine.EngineHarness):
    def setUp(self):
        self.make()

    def rest(self, **overrides):
        return quick(**{"position": "Rest", "rest_ms": 200, "rest_px": 5, **overrides})

    def settle(self, seconds=0.35):
        time.sleep(seconds)

    def test_one_click_for_each_rest(self):
        self.engine.start(self.rest())
        self.settle()
        self.assertEqual(self.mouse.presses(), [])  # the mouse hasn't moved yet
        for spot in ((300, 300), (400, 300)):
            self.mouse.pos = spot
            self.settle(0.6)  # long enough for two rests, but only one counts
        self.assertEqual([p[2] for p in self.mouse.presses()], [(300, 300), (400, 300)])

    def test_small_movements_still_count_as_resting(self):
        self.engine.start(self.rest())
        self.settle(0.05)
        self.mouse.pos = (300, 300)
        for offset in (3, -3, 4, -4, 2, 0):
            self.settle(0.05)
            self.mouse.pos = (300 + offset, 300)
        self.settle(0.1)
        self.assertEqual(len(self.mouse.presses()), 1)

    def test_resuming_needs_a_fresh_move(self):
        self.engine.start(self.rest())
        self.settle(0.05)
        self.mouse.pos = (300, 300)
        self.settle(0.1)
        self.engine.pause()
        self.settle(0.1)
        self.engine.resume()
        self.settle()
        self.assertEqual(self.mouse.presses(), [])

    def test_limits_apply(self):
        self.engine.start(self.rest(repeat_count=1))
        self.settle(0.05)
        self.mouse.pos = (300, 300)
        done = self.wait_for("finished")
        self.assertEqual((done["reason"], done["clicks"]), ("Finished", 1))
        self.engine.join(1)
        self.engine.start(self.rest(time_limit_s=1))
        self.assertEqual(self.wait_for("finished")["reason"], "Time limit reached")

    def test_resting_outside_the_target_window_does_nothing(self):
        self.engine.start(self.rest(use_window=True, window_exe="a.exe", window_cls="A",
                                    repeat_count=1))
        self.settle(0.05)
        self.mouse.pos = (10, 10)
        self.settle()
        self.assertEqual(self.mouse.presses(), [])
        for pos in ((1100, 600), (1200, 700)):
            self.mouse.pos = pos
            self.settle(0.1)
        self.assertEqual(self.wait_for("finished")["reason"], "Finished")
        self.assertEqual(len(self.mouse.presses()), 1)

    def test_text_and_reset(self):
        s = Settings(position="Rest", randomize=True)
        self.assertEqual(run_text(s), "Left-click each time the mouse rests for 1 sec "
                                      "until you press F6.")
        self.assertEqual(section_texts(s)["Speed"], "After a 1 sec rest")
        self.assertEqual(active_advanced_options(s), ["rest to click"])
        self.assertEqual(reset_advanced_options(s).position, "Cursor")

    def test_ring_stays_off_the_cursor_and_on_screen(self):
        screen = (0, 0, 1000, 800)
        for point in ((0, 0), (500, 400), (999, 799), (999, 0)):
            x, y = ring_corner(point, 26, 16, screen)
            self.assertTrue(0 <= x and x + 26 <= 1000 and 0 <= y and y + 26 <= 800)
            self.assertFalse(x <= point[0] < x + 26 and y <= point[1] < y + 26)


class ClickLockTests(unittest.TestCase):
    def setUp(self):
        self.mouse = FakeMouse()
        self.lock = ClickLock(self.mouse)

    def test_press_and_release(self):
        self.lock.press("Left")
        self.assertEqual(self.mouse.down, {"Left"})
        self.assertTrue(self.lock.release())
        self.assertEqual(self.mouse.down, set())
        self.assertFalse(self.lock.release())

    def test_blocked_press_holds_nothing(self):
        self.mouse.fail_press = True
        with self.assertRaises(OSError):
            self.lock.press("Left")
        self.assertIsNone(self.lock.held)

    def test_a_real_click_ends_the_lock(self):
        self.lock.press("Right")
        self.assertFalse(self.lock.released_by_hand("Left"))
        self.assertTrue(self.lock.released_by_hand("Right"))
        self.assertIsNone(self.lock.held)

    def test_corners(self):
        self.assertFalse(self.lock.at_corner())
        self.mouse.pos = (1919, 0)
        self.assertTrue(self.lock.at_corner())


class TemplateTests(unittest.TestCase):
    def test_setups_are_valid_and_survive_saving(self):
        self.assertEqual(len({t.name for t in TEMPLATES}), len(TEMPLATES))
        for template in TEMPLATES:
            with self.subTest(name=template.name):
                validate(template.settings)
                saved = {**to_dict(template.settings), "schema": 3}
                saved["sequence"] = list(saved["sequence"])
                self.assertEqual(from_dict(saved), template.settings)
                self.assertEqual(bool(template.prompt), template.settings.position == "Fixed")
