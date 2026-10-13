import threading
import time

from steadyclick.config import Settings, Step
from test_engine import EngineHarness, FakeMouse


class ReleaseSafetyTests(EngineHarness):
    def test_follow_mouse_never_clicks_outside_target(self):
        engine = self.make()
        engine.start(Settings(use_window=True, window_exe="app.exe", repeat_count=1,
                              corner_failsafe=False))
        self.assertIn("outside", self.wait_for("finished")["reason"])
        self.assertEqual(self.mouse.presses(), [])

    def test_fixed_and_sequence_points_must_stay_inside_target(self):
        for position in ("Fixed", "Sequence"):
            with self.subTest(position=position):
                engine = self.make()
                engine.start(Settings(use_window=True, window_exe="app.exe", position=position,
                                      x=-10, y=0, sequence=(Step(-10, 0),), repeat_count=1,
                                      corner_failsafe=False))
                self.assertIn("outside", self.wait_for("finished")["reason"])
                self.assertEqual(self.mouse.presses(), [])

    def test_burst_cap_spaces_individual_presses(self):
        mouse = FakeMouse()
        times = []
        original = mouse.press
        def press(button):
            times.append(time.perf_counter())
            original(button)
        mouse.press = press
        engine = self.make(mouse)
        engine.start(Settings(interval_ms=10, burst_count=8, burst_gap_ms=1,
                              repeat_count=2, corner_failsafe=False))
        self.assertEqual(self.wait_for("finished")["clicks"], 16)
        self.assertTrue(all(b - a >= 0.009 for a, b in zip(times, times[1:])))

    def test_time_limit_interrupts_hold_and_releases_button(self):
        engine = self.make()
        began = time.perf_counter()
        engine.start(Settings(click_type="hold", hold_ms=60_000, time_limit_s=1,
                              corner_failsafe=False))
        done = self.wait_for("finished")
        self.assertEqual(done["reason"], "Time limit reached")
        self.assertLess(time.perf_counter() - began, 1.8)
        self.assertGreaterEqual(done["active_s"], 0.99)
        self.assertEqual(self.mouse.down, set())

    def test_time_limit_interrupts_burst(self):
        engine = self.make()
        engine.start(Settings(burst_count=1000, burst_gap_ms=100, time_limit_s=1,
                              corner_failsafe=False))
        done = self.wait_for("finished")
        self.assertEqual(done["reason"], "Time limit reached")
        self.assertLess(done["clicks"], 1000)

    def test_corner_stop_interrupts_hold(self):
        mouse = FakeMouse()
        pressed = threading.Event()
        original = mouse.press
        def press(button):
            original(button)
            pressed.set()
        mouse.press = press
        engine = self.make(mouse)
        engine.start(Settings(click_type="hold", hold_ms=60_000))
        self.assertTrue(pressed.wait(1))
        mouse.pos = (0, 0)
        self.assertIn("corner", self.wait_for("finished", timeout=1)["reason"])
        self.assertEqual(mouse.down, set())

    def test_target_lost_during_hold_releases_button(self):
        mouse = FakeMouse(pos=(1100, 600))
        pressed = threading.Event()
        original = mouse.press
        def press(button):
            original(button)
            pressed.set()
        mouse.press = press
        engine = self.make(mouse)
        engine.start(Settings(use_window=True, window_exe="app.exe", click_type="hold",
                              hold_ms=60_000, corner_failsafe=False))
        self.assertTrue(pressed.wait(1))
        self.windows.front = False
        self.assertIn("lost focus", self.wait_for("finished", timeout=1)["reason"])
        self.assertEqual(mouse.down, set())
