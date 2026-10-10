import unittest

from steadyclick.config import Step
from steadyclick.recorder import StepBuilder


class StepBuilderTests(unittest.TestCase):
    def click(self, b, t, x, y, button="Left", held=0.05):
        b.press(t, x, y, button)
        b.release(t + held, button)

    def test_single_clicks_and_delays(self):
        b = StepBuilder()
        self.click(b, 0.0, 10, 10)
        self.click(b, 1.0, 50, 60, "Right")
        steps = b.steps(final_delay_ms=700)
        self.assertEqual(steps, [Step(10, 10, "Left", "single", 100, 1000),
                                 Step(50, 60, "Right", "single", 100, 700)])

    def test_quick_repeats_at_one_spot_become_double_and_triple(self):
        b = StepBuilder()
        for t in (0.0, 0.15, 0.30, 0.45):
            self.click(b, t, 100, 100, held=0.03)
        steps = b.steps()
        self.assertEqual([s.click_type for s in steps], ["triple", "single"])
        # the second step starts 450 ms after the first; a triple takes 100 ms itself
        self.assertEqual(steps[0].delay_ms, 350)

    def test_moving_or_switching_buttons_breaks_a_double(self):
        b = StepBuilder()
        self.click(b, 0.0, 100, 100)
        self.click(b, 0.1, 140, 100)
        self.click(b, 0.2, 140, 100, "Right")
        self.assertEqual([s.click_type for s in b.steps()], ["single"] * 3)

    def test_long_press_is_a_hold(self):
        b = StepBuilder()
        self.click(b, 0.0, 5, 5, held=1.25)
        self.click(b, 2.0, 5, 5)
        first = b.steps()[0]
        self.assertEqual((first.click_type, first.hold_ms, first.delay_ms), ("hold", 1250, 750))

    def test_converts_to_window_coordinates(self):
        b = StepBuilder(to_local=lambda x, y: (x - 1000, y - 500))
        self.click(b, 0.0, 1010, 520)
        self.assertEqual((b.steps()[0].x, b.steps()[0].y), (10, 20))

    def test_release_without_press_is_ignored(self):
        b = StepBuilder()
        b.release(0.0, "Left")
        self.assertEqual(b.steps(), [])


if __name__ == "__main__":
    unittest.main()
