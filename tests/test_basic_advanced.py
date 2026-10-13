from dataclasses import replace
import unittest
from steadyclick.config import Settings, Step, active_advanced_options, reset_advanced_options


class BasicAdvancedTests(unittest.TestCase):
    def test_defaults_do_not_show_a_notice(self):
        self.assertEqual(active_advanced_options(Settings()), [])
        self.assertEqual(active_advanced_options(Settings(click_type="double", repeat_count=10)), [])

    def test_notice_describes_effective_settings(self):
        s = Settings(position="Sequence", sequence=(Step(),), burst_count=5,
                     click_type="triple", randomize=True, trigger_button="Right",
                     use_window=True, speed_guard=False)
        options = active_advanced_options(s)
        for name in ("sequence", "random timing", "mouse-hold start", "target window", "speed cap off"):
            self.assertIn(name, options)
        self.assertNotIn("bursts", options)
        self.assertNotIn("triple clicks", options)

    def test_inactive_position_options_are_not_reported(self):
        self.assertEqual(active_advanced_options(Settings(spread_px=5, return_cursor=True,
                                                         pause_on_move=True)), [])

    def test_reset_preserves_basic_choices_saved_steps_and_app_preferences(self):
        s = Settings(interval_ms=250, button="Right", position="Fixed", x=10, y=20,
                     click_type="double", repeat_count=15, sequence=(Step(3, 4),),
                     window_exe="app.exe", randomize=True, burst_count=5, spread_px=8,
                     use_window=True, start_delay_s=2, time_limit_s=5, trigger_button="Left",
                     pause_on_move=True, speed_guard=False, corner_failsafe=False,
                     theme="dark", toggle_hotkey="f8")
        reset = reset_advanced_options(s)
        self.assertEqual(active_advanced_options(reset), [])
        for field in ("interval_ms", "button", "position", "x", "y", "click_type", "repeat_count",
                      "sequence", "window_exe", "theme", "toggle_hotkey"):
            self.assertEqual(getattr(reset, field), getattr(s, field))
        self.assertTrue(reset.speed_guard and reset.corner_failsafe)

    def test_reset_sequence_and_hold_returns_to_basic_playback(self):
        s = Settings(position="Sequence", click_type="hold", sequence=(Step(),))
        reset = reset_advanced_options(s)
        self.assertEqual((reset.position, reset.click_type), ("Cursor", "single"))
        self.assertEqual(reset.sequence, s.sequence)
        self.assertEqual(reset_advanced_options(reset), reset)
