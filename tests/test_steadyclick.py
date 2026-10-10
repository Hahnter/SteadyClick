import queue
import threading
import unittest
from unittest.mock import patch

import steadyclick as app


class SettingsTests(unittest.TestCase):
    def test_defaults_are_valid(self):
        app.validate(app.Settings())

    def test_invalid_interval_and_hotkey(self):
        with self.assertRaises(ValueError):
            app.validate(app.Settings(interval_ms=0))
        with self.assertRaises(ValueError):
            app.validate(app.Settings(hotkey="esc"))

    def test_variance_never_creates_nonpositive_wait(self):
        settings = app.Settings(interval_ms=1, randomize=True, variance_ms=500)
        with patch.object(app.random, "uniform", return_value=-500):
            self.assertEqual(app.interval_seconds(settings), 0.001)


class WorkerTests(unittest.TestCase):
    def test_repeat_limit_counts_double_clicks(self):
        clicker = app.SteadyClick.__new__(app.SteadyClick)
        clicker.events = queue.SimpleQueue()
        settings = app.Settings(clicks_per_action=2, repeat_count=3)
        with patch.object(app, "click") as click, patch.object(app, "interval_seconds", return_value=0):
            clicker._run(1, settings, threading.Event())
        self.assertEqual(click.call_count, 6)
        events = []
        while not clicker.events.empty():
            events.append(clicker.events.get())
        self.assertEqual(events[-1], (1, "finished", (6, "Done")))

    def test_cancelled_start_delay_does_not_click(self):
        clicker = app.SteadyClick.__new__(app.SteadyClick)
        clicker.events = queue.SimpleQueue()
        stop = threading.Event()
        stop.set()
        with patch.object(app, "click") as click:
            clicker._run(1, app.Settings(start_delay_s=3), stop)
        click.assert_not_called()


if __name__ == "__main__":
    unittest.main()
