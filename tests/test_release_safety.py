import threading
import time

from steadyclick.config import Settings, Step
from steadyclick.engine import State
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

    def test_follow_mouse_waits_until_cursor_leaves_the_app(self):
        mouse = FakeMouse(pos=(100, 100))
        mouse.app_rect = (0, 0, 200, 200)
        engine = self.make(mouse)
        engine.start(Settings(repeat_count=3, corner_failsafe=False, time_limit_s=1))
        self.wait_for("state", state=State.BLOCKED, over_app=True)
        engine.pause()
        self.wait_for("state", state=State.PAUSED)
        engine.resume()
        self.wait_for("state", state=State.BLOCKED, over_app=True)
        time.sleep(1.1)  # waiting doesn't use up the time limit
        self.assertEqual(mouse.presses(), [])
        mouse.pos = (500, 500)
        self.assertEqual(self.wait_for("finished")["reason"], "Finished")
        self.assertEqual([p[2] for p in mouse.presses()], [(500, 500)] * 3)

    def test_burst_stops_clicking_when_cursor_returns_to_the_app(self):
        mouse = FakeMouse(pos=(500, 500))
        mouse.app_rect = (0, 0, 200, 200)
        engine = self.make(mouse)
        engine.start(Settings(burst_count=1000, burst_gap_ms=10, corner_failsafe=False))
        time.sleep(0.1)
        mouse.pos = (100, 100)
        self.wait_for("state", state=State.BLOCKED, over_app=True)
        engine.stop()
        self.wait_for("finished")
        self.assertTrue(mouse.presses())
        self.assertTrue(all(p[2] == (500, 500) for p in mouse.presses()))

    def test_fixed_spot_starts_with_the_cursor_on_the_app(self):
        mouse = FakeMouse(pos=(100, 100))
        mouse.app_rect = (0, 0, 200, 200)
        engine = self.make(mouse)
        engine.start(Settings(position="Fixed", x=500, y=500, repeat_count=2,
                              corner_failsafe=False))
        self.assertEqual(self.wait_for("finished")["clicks"], 2)
