import unittest

from steadyclick.config import Step, check_field, step_from_dict
from steadyclick.ui.mini import covered, free_corner
from steadyclick.ui.overlays import group_points
from steadyclick.ui.sequence import drop_index

WORK = (0, 0, 1000, 800)
SIZE = (300, 60)


class MiniPlacementTests(unittest.TestCase):
    def test_prefers_the_bottom_right(self):
        self.assertEqual(free_corner(WORK, SIZE, [], 10), (690, 730))

    def test_moves_off_click_points_and_their_margin(self):
        for point in ((900, 760), (685, 725)):
            corner = free_corner(WORK, SIZE, [point], 10)
            self.assertEqual(corner, (10, 730))
            self.assertEqual(covered(corner, SIZE, [point], 10), 0)

    def test_uses_the_least_covered_corner_when_none_is_free(self):
        points = [(900, 760), (900, 761), (100, 760), (100, 761), (900, 30), (100, 30), (101, 31)]
        self.assertEqual(free_corner(WORK, SIZE, points, 10), (690, 10))


class SequenceHelperTests(unittest.TestCase):
    def test_drop_index(self):
        steps = list("abcd")
        for start, gap, result in ((0, 0, "abcd"), (0, 1, "abcd"), (0, 2, "bacd"),
                                   (0, 4, "bcda"), (3, 0, "dabc"), (2, 1, "acbd")):
            moved = list(steps)
            moved.insert(drop_index(start, gap), moved.pop(start))
            self.assertEqual("".join(moved), result, (start, gap))

    def test_steps_on_one_spot_share_a_label(self):
        points = [(1, (5, 5)), (2, (9, 9)), (3, (5, 5))]
        self.assertEqual(group_points(points), [(5, 5, "1, 3"), (9, 9, "2")])
        self.assertEqual(group_points([(i, (0, 0)) for i in range(1, 7)]), [(0, 0, "1, 2, 3, 4…")])


class StepNameTests(unittest.TestCase):
    def test_older_steps_have_no_name(self):
        self.assertEqual(step_from_dict({"x": 1, "y": 2}), Step(1, 2))

    def test_a_bad_name_does_not_lose_the_step(self):
        for name in (None, 5, "a\nb", "x" * 41):
            self.assertEqual(step_from_dict({"x": 1, "y": 2, "name": name}), Step(1, 2))

    def test_long_names_are_explained(self):
        with self.assertRaisesRegex(ValueError, "40 characters"):
            check_field("name", "x" * 41)
