from types import SimpleNamespace
import threading
import unittest
from unittest.mock import Mock, patch

from steadyclick.click_lock import ClickLock
from steadyclick.config import (Settings, Store, export_profile, from_dict, import_profile,
                                store_from_dict, validate)
from steadyclick.engine import Engine
from steadyclick.hold_trigger import HoldTrigger, MouseHoldListener
from steadyclick.ui.main import MainWindow
from test_engine import FakeMouse


class HoldTriggerTests(unittest.TestCase):
    def setUp(self):
        self.trigger = HoldTrigger()
        self.trigger.configure("Left", 500)

    def test_short_press_does_not_start(self):
        self.trigger.event("Left", True, 10)
        self.assertFalse(self.trigger.due(10.49))
        self.trigger.event("Left", False, 10.49)
        self.assertFalse(self.trigger.due(20))

    def test_threshold_starts_once_until_fresh_press(self):
        self.trigger.event("Left", True, 10)
        self.assertTrue(self.trigger.due(10.5))
        self.assertFalse(self.trigger.due(20))  # includes runs ended by a limit
        self.assertTrue(self.trigger.event("Left", False, 20))
        self.trigger.event("Left", True, 21)
        self.assertTrue(self.trigger.due(21.5))

    def test_right_button_and_other_button_release(self):
        self.trigger.configure("Right", 1000)
        self.trigger.event("Left", True, 0)
        self.assertFalse(self.trigger.due(10))
        self.trigger.event("Right", True, 10)
        self.assertFalse(self.trigger.event("Left", False, 11))
        self.assertTrue(self.trigger.due(11))
        self.assertTrue(self.trigger.event("Right", False, 12))

    def test_cancellation_requires_new_press(self):
        self.trigger.event("Left", True, 10)
        self.trigger.cancel()
        self.assertFalse(self.trigger.due(20))
        self.trigger.event("Left", False, 20)
        self.trigger.event("Left", True, 21)
        self.assertTrue(self.trigger.due(22))

    def test_ignored_press_and_disabled_trigger(self):
        self.trigger.event("Left", True, 0, ignored=True)
        self.assertFalse(self.trigger.due(10))
        self.assertFalse(self.trigger.event("Left", False, 10))
        self.trigger.configure("Off", 500)
        self.trigger.event("Off", True, 11)
        self.trigger.event("Left", True, 11)
        self.assertFalse(self.trigger.due(20))

    def test_config_changes_clear_pending_hold(self):
        self.trigger.event("Left", True, 10)
        self.assertTrue(self.trigger.configure("Left", 1000))
        self.assertFalse(self.trigger.due(20))
        self.trigger.event("Left", True, 21)
        self.assertFalse(self.trigger.configure("Left", 1000))
        self.assertTrue(self.trigger.due(22))

    def test_duplicate_press_does_not_reset_delay(self):
        self.trigger.event("Left", True, 10)
        self.trigger.event("Left", True, 10.4)
        self.assertTrue(self.trigger.due(10.5))

    def test_listener_filters_injected_presses_and_releases(self):
        listener = MouseHoldListener.__new__(MouseHoldListener)
        trigger = self.trigger
        listener._on_click = lambda x, y, button, pressed, when: trigger.event(button, pressed, when)
        left = SimpleNamespace(name="left")
        with patch("steadyclick.hold_trigger.time.perf_counter", return_value=10):
            listener._click(1, 2, left, True, injected=True)
            self.assertFalse(trigger.due(20))
            listener._click(1, 2, left, True)
            listener._click(1, 2, left, False, injected=True)
            self.assertTrue(trigger.due(10.5))
            listener._click(1, 2, left, False)
            self.assertIsNone(trigger.pressed_at)


class HoldSettingsTests(unittest.TestCase):
    def test_validation_and_old_settings_default_to_off(self):
        self.assertEqual(from_dict({"interval_ms": 50}).trigger_button, "Off")
        for button in ("Off", "Left", "Right"):
            validate(Settings(trigger_button=button, trigger_delay_ms=1))
            validate(Settings(trigger_button=button, trigger_delay_ms=60_000))
        for delay in (0, 60_001, True, 1.5, "500"):
            with self.subTest(delay=delay), self.assertRaises(ValueError):
                validate(Settings(trigger_delay_ms=delay))
        with self.assertRaises(ValueError):
            validate(Settings(trigger_button="Middle"))
        loaded = from_dict({"trigger_button": "Middle", "trigger_delay_ms": -1, "button": "Right"})
        self.assertEqual((loaded.trigger_button, loaded.trigger_delay_ms, loaded.button),
                         ("Off", 500, "Right"))

    def test_profile_round_trip_and_export(self):
        s = Settings(trigger_button="Right", trigger_delay_ms=750)
        store = Store()
        store.update(s)
        store.add("Other", Settings(trigger_button="Left", trigger_delay_ms=100))
        loaded = store_from_dict(store.to_json())
        self.assertEqual(loaded.current(), s)
        self.assertEqual(loaded.compose("Other").trigger_delay_ms, 100)
        self.assertEqual(import_profile(export_profile("Hold", s)), ("Hold", s))


class HoldWindowTests(unittest.TestCase):
    """Exercise UI event routing without requiring a Windows desktop."""

    def setUp(self):
        self.window = MainWindow.__new__(MainWindow)
        self.window.click_lock = ClickLock(FakeMouse())
        self.window.hold_trigger = HoldTrigger()
        self.window.hold_trigger.configure("Left", 500)
        self.window.run_id = None
        self.window.hold_run_id = None
        self.window.picker = self.window.editor = self.window.hotkey_window = None
        self.window.marker = self.window.mini = None
        self.window.root = Mock()
        self.window.root.grab_current.return_value = None
        self.window.engine = Mock()
        self.window.start = Mock()
        self.window._own_hwnds = Mock(return_value=[123])
        self.native_window = patch("steadyclick.ui.main.winapi.window_at", return_value=456)
        self.native_window.start()
        self.addCleanup(self.native_window.stop)

    def test_start_on_hold_and_stop_on_release(self):
        w = self.window
        w._mouse_hold(10, 20, "Left", True, 10)
        with patch("steadyclick.ui.main.time.perf_counter", return_value=10.5):
            w._check_hold()
        w.start.assert_called_once_with(from_hold=True)
        w.run_id = w.hold_run_id = 7
        w._mouse_hold(10, 20, "Left", False, 11)
        w.engine.stop.assert_called_once()
        self.assertIsNone(w.hold_run_id)

    def test_release_does_not_stop_manual_or_newer_run(self):
        w = self.window
        for hold_id in (None, 6):
            w.run_id = None
            w._mouse_hold(10, 20, "Left", True, 10)
            w.run_id, w.hold_run_id = 7, hold_id
            w._mouse_hold(10, 20, "Left", False, 11)
        w.engine.stop.assert_not_called()

    def test_controls_and_busy_windows_do_not_start(self):
        w = self.window
        with patch("steadyclick.ui.main.winapi.window_at", return_value=123):
            w._mouse_hold(10, 20, "Left", True, 10)
        self.assertIsNone(w.hold_trigger.pressed_at)
        for field in ("picker", "editor", "hotkey_window", "run_id"):
            with self.subTest(field=field):
                setattr(w, field, Mock())
                w._mouse_hold(10, 20, "Left", True, 10)
                setattr(w, field, None)
                with patch("steadyclick.ui.main.time.perf_counter", return_value=20):
                    w._check_hold()
        w.start.assert_not_called()

    def test_editor_opened_during_pending_hold_cancels_it(self):
        w = self.window
        w._mouse_hold(10, 20, "Left", True, 10)
        w.editor = Mock()
        w._check_hold()
        w.editor = None
        with patch("steadyclick.ui.main.time.perf_counter", return_value=20):
            w._check_hold()
        w.start.assert_not_called()

    def test_disabling_trigger_stops_its_run(self):
        w = self.window
        w.run_id = w.hold_run_id = 7
        w._configure_hold("Off", 500)
        w.engine.stop.assert_called_once()

    def test_escape_cancels_pending_hold(self):
        w = self.window
        w.capturing = None
        w._mouse_hold(10, 20, "Left", True, 10)
        w._combo("esc")
        with patch("steadyclick.ui.main.time.perf_counter", return_value=20):
            w._check_hold()
        w.start.assert_not_called()
        w.engine.stop.assert_called_once()

    def test_release_interrupts_real_engine_hold_and_start_delay(self):
        for start_delay in (0, 3600):
            with self.subTest(start_delay=start_delay):
                w = self.window
                ready = threading.Event()
                mouse = FakeMouse()
                original_press = mouse.press

                def press(button):
                    original_press(button)
                    ready.set()

                mouse.press = press

                def emit(kind, run, data):
                    if start_delay and kind == "countdown":
                        ready.set()

                engine = Engine(emit, mouse=mouse, timer=lambda on: None)
                self.addCleanup(engine.join, 1)
                self.addCleanup(engine.stop)
                w.engine = engine
                w.run_id = w.hold_run_id = None
                w.store = Mock()
                w._save = Mock()
                w._preflight = Mock()
                w._settings = Mock(return_value=Settings(
                    trigger_button="Left", click_type="hold", hold_ms=60_000,
                    start_delay_s=start_delay, corner_failsafe=False))
                w.count_label = Mock()
                w._set_stats = Mock()
                w._set_running_labels = Mock()
                w.start = MainWindow.start.__get__(w)
                w._mouse_hold(10, 20, "Left", True, 10)
                with patch("steadyclick.ui.main.time.perf_counter", return_value=10.5):
                    w._check_hold()
                self.assertIsNotNone(w.hold_run_id)
                self.assertTrue(ready.wait(1), "Engine did not begin the selected action")
                w._mouse_hold(10, 20, "Left", False, 11)
                self.assertTrue(engine.join(1), "Physical release did not stop the engine")
                if start_delay:
                    self.assertEqual(mouse.presses(), [])
                else:
                    self.assertEqual([entry[:2] for entry in mouse.log],
                                     [("press", "Left"), ("release", "Left")])

    def test_a_locked_button_does_not_start_a_hold_run(self):
        self.window.click_lock.press("Left")
        self.assertTrue(self.window._hold_blocked())



if __name__ == "__main__":
    unittest.main()
