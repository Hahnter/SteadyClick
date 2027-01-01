import struct
import unittest
import zlib

from scripts.screenshot import bgrx_to_rgb
from steadyclick.icon import encode_png, png


class ImageTests(unittest.TestCase):
    def test_png_keeps_size_and_pixels(self):
        pixels = bytes(range(18))
        data = encode_png(3, 2, pixels)
        self.assertEqual(struct.unpack(">IIBB", data[16:26]), (3, 2, 8, 2))
        length = struct.unpack(">I", data[33:37])[0]
        self.assertEqual(zlib.decompress(data[41:41 + length]),
                         b"\0" + pixels[:9] + b"\0" + pixels[9:])
        self.assertEqual(struct.unpack(">IIBB", png(16)[16:26]), (16, 16, 8, 6))
        with self.assertRaises(ValueError):
            encode_png(3, 3, pixels)

    def test_windows_pixels_become_rgb(self):
        self.assertEqual(bgrx_to_rgb(bytes((3, 2, 1, 0, 6, 5, 4, 0))), bytes((1, 2, 3, 4, 5, 6)))
