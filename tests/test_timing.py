import random
import unittest

from steadyclick.timing import RunStats, Scheduler, cps_to_ms, ms_to_cps, sample_interval_ms


class ConversionTests(unittest.TestCase):
    def test_cps_and_ms(self):
        for cps, ms in ((1, 1000), (5, 200), (10, 100), (20, 50)):
            self.assertAlmostEqual(cps_to_ms(cps), ms)
            self.assertAlmostEqual(ms_to_cps(ms), cps)
        with self.assertRaises(ValueError):
            cps_to_ms(0)
        with self.assertRaises(ValueError):
            ms_to_cps(-1)


class IntervalTests(unittest.TestCase):
    def test_variance_never_goes_below_minimum(self):
        rng = random.Random(1)
        for _ in range(1000):
            self.assertGreaterEqual(sample_interval_ms(5, 500, 10, rng), 10)

    def test_variance_stays_in_range(self):
        rng = random.Random(2)
        values = [sample_interval_ms(100, 20, 1, rng) for _ in range(1000)]
        self.assertTrue(all(80 <= v <= 120 for v in values))
        self.assertEqual(sample_interval_ms(100, 0, 1), 100)


class SchedulerTests(unittest.TestCase):
    def test_deadlines_do_not_accumulate_overhead(self):
        sched = Scheduler(0.0)
        now = 0.0
        for _ in range(1000):
            now += 0.003  # every action finishes 3 ms after its deadline
            now = sched.next(0.1, now)
        self.assertAlmostEqual(sched.deadline, 100.0, places=6)

    def test_falling_far_behind_resyncs_instead_of_bursting(self):
        sched = Scheduler(0.0)
        self.assertEqual(sched.next(0.1, now=5.0), 5.0)

    def test_shift_moves_schedule(self):
        sched = Scheduler(1.0)
        sched.shift(2.5)
        self.assertEqual(sched.next(0.5, 3.5), 4.0)


class StatsTests(unittest.TestCase):
    def test_measures_steady_run(self):
        stats = RunStats(100)
        for i in range(11):
            stats.record(i * 0.1)
        self.assertAlmostEqual(stats.mean_interval_ms, 100)
        self.assertAlmostEqual(stats.jitter_ms, 0, places=6)
        self.assertAlmostEqual(stats.drift_pct, 0, places=6)
        self.assertAlmostEqual(stats.average_cps, 10)
        self.assertAlmostEqual(stats.current_cps(), 10)

    def test_pause_gap_is_not_an_interval(self):
        stats = RunStats(100)
        stats.record(0.0)
        stats.record(0.1)
        stats.break_chain()
        stats.record(60.0)
        stats.record(60.1)
        self.assertAlmostEqual(stats.mean_interval_ms, 100)
        self.assertEqual(stats.actions, 4)

    def test_empty(self):
        snap = RunStats(100).snapshot()
        self.assertIsNone(snap["average_cps"])
        self.assertIsNone(snap["jitter_ms"])


if __name__ == "__main__":
    unittest.main()
