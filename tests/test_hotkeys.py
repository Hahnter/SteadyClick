import unittest

from steadyclick.hotkeys import HotkeyMatcher, combine, format_hotkey, parse_hotkey


class ParseTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_hotkey("f6"), (frozenset(), "f6"))
        self.assertEqual(parse_hotkey("Ctrl+Shift+A"), (frozenset({"ctrl", "shift"}), "a"))
        self.assertEqual(parse_hotkey("ctrl_l+f6"), (frozenset({"ctrl"}), "f6"))

    def test_rejects(self):
        for bad in ("", "+", "esc", "ctrl+esc", "shift", "ctrl+", "foo+a", "alt+alt+a"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_hotkey(bad)

    def test_format(self):
        self.assertEqual(format_hotkey("f6"), "F6")
        self.assertEqual(format_hotkey("shift+ctrl+a"), "Ctrl+Shift+A")
        self.assertEqual(format_hotkey("page_up"), "PgUp")
        self.assertEqual(format_hotkey(""), "None")

    def test_combine_orders_modifiers(self):
        self.assertEqual(combine({"shift", "ctrl"}, "a"), "ctrl+shift+a")


class MatcherTests(unittest.TestCase):
    def test_combo_and_repeat(self):
        m = HotkeyMatcher()
        self.assertIsNone(m.key_down("ctrl_l"))
        self.assertEqual(m.key_down("f6"), "ctrl+f6")
        self.assertIsNone(m.key_down("f6"))  # auto-repeat
        m.key_up("f6")
        m.key_up("ctrl_l")
        self.assertEqual(m.key_down("f6"), "f6")

    def test_left_and_right_modifiers_are_the_same(self):
        m = HotkeyMatcher()
        m.key_down("shift_r")
        self.assertEqual(m.key_down("a"), "shift+a")

    def test_stuck_modifier_is_dropped(self):
        m = HotkeyMatcher(modifier_is_down=lambda name: False)
        m.key_down("cmd")  # the key-up never arrives, as after Win+L
        self.assertEqual(m.key_down("f6"), "f6")


if __name__ == "__main__":
    unittest.main()
