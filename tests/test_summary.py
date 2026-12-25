import unittest

from steadyclick.config import Settings, Step
from steadyclick.summary import duration, run_text, section_texts


class SummaryTests(unittest.TestCase):
    def test_durations_use_the_natural_unit(self):
        for ms, text in ((62.5, "62.5 ms"), (1000, "1 sec"), (90_000, "1.5 min")):
            self.assertEqual(duration(ms), text)

    def test_default_run(self):
        self.assertEqual(run_text(Settings()),
                         "Left click every 100 ms at the cursor, until you press F6.")

    def test_run_names_everything_that_changes_it(self):
        text = run_text(Settings(position="Fixed", x=5, y=9, click_type="double", burst_count=3,
                                 randomize=True, variance_ms=20, start_delay_s=3, repeat_count=1,
                                 time_limit_s=60, use_window=True, window_title="Notepad"))
        self.assertEqual(text, "After 3 sec: Left double-click ×3 every 100 ms ±20 ms at 5, 9 "
                               "in Notepad, for 1 action or 1 min.")

    def test_sequences(self):
        self.assertIn("no steps", run_text(Settings(position="Sequence")))
        s = Settings(position="Sequence", sequence=(Step(), Step()), repeat_count=4)
        self.assertEqual(run_text(s), "Play 2 steps, for 4 loops.")
        self.assertEqual(section_texts(s)["Click"], "Set by each step")

    def test_sections_flag_disabled_protection(self):
        self.assertEqual(section_texts(Settings())["Safety"], "Corners on, cap 100/sec")
        off = Settings(corner_failsafe=False, speed_guard=False)
        self.assertEqual(section_texts(off)["Safety"], "Corners OFF, cap OFF")
        self.assertEqual(section_texts(Settings())["Run limits"], "None")
