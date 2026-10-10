import unittest

from steadyclick.ui.theme import DARK, LIGHT, TEXT_PAIRS


def luminance(hex_colour):
    channels = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


class ContrastTests(unittest.TestCase):
    def test_text_meets_wcag_aa_in_both_themes(self):
        for name, palette in (("light", LIGHT), ("dark", DARK)):
            self.assertEqual(set(palette), set(LIGHT), name)
            for text, background in TEXT_PAIRS:
                ratio = contrast(palette[text], palette[background])
                with self.subTest(theme=name, text=text, background=background):
                    self.assertGreaterEqual(ratio, 4.5, f"{ratio:.2f}:1")


if __name__ == "__main__":
    unittest.main()
