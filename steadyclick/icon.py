"""The SteadyClick icon, drawn in code so the repository holds no binary art.

A white target mark on a blue rounded square, rendered with signed
distance fields for smooth edges at any size. `png()` feeds Tk and the tray;
`write_ico()` makes the .exe icon at build time.
"""

from __future__ import annotations

import math
from pathlib import Path
import struct
import zlib

BLUE = (0x17, 0x69, 0xD2)
WHITE = (0xFF, 0xFF, 0xFF)


def _box(px, py, cx, cy, hw, hh, r=0.0):
    qx, qy = abs(px - cx) - hw + r, abs(py - cy) - hh + r
    return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r


def _coverage(distance: float) -> float:
    return min(1.0, max(0.0, 0.5 - distance))


def pixels(size: int) -> list[list[tuple[int, int, int, int]]]:
    s = float(size)
    c = s / 2
    ring, stroke = 0.27 * s, max(1.2, 0.085 * s)
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            px, py = x + 0.5, y + 0.5
            bg = _box(px, py, c, c, c - 0.02 * s, c - 0.02 * s, 0.22 * s)
            mark = abs(math.hypot(px - c, py - c) - ring) - stroke / 2
            for lo, hi in ((0.13 * s, 0.35 * s), (0.65 * s, 0.87 * s)):
                mid, half = (lo + hi) / 2, (hi - lo) / 2
                mark = min(mark, _box(px, py, c, mid, stroke / 2, half),
                           _box(px, py, mid, c, half, stroke / 2))
            mark = min(mark, math.hypot(px - c, py - c) - max(0.9, 0.06 * s))
            alpha, white = _coverage(bg), _coverage(mark)
            rgb = tuple(round(w * white + b * (1 - white)) for w, b in zip(WHITE, BLUE))
            row.append((*rgb, round(alpha * 255)))
        rows.append(row)
    return rows


def png(size: int) -> bytes:
    return encode_png(size, size, bytes(v for row in pixels(size) for p in row for v in p),
                      alpha=True)


def encode_png(width: int, height: int, data: bytes, alpha: bool = False) -> bytes:
    """Encode RGB (or RGBA) bytes, top row first."""
    stride = width * (4 if alpha else 3)
    if len(data) != stride * height:
        raise ValueError("The pixel data doesn't match the image size.")
    raw = b"".join(b"\0" + data[y * stride:(y + 1) * stride] for y in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", width, height, 8, 6 if alpha else 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def write_ico(path: Path, sizes=(16, 20, 24, 32, 40, 48, 64, 256)) -> None:
    """Windows .ico with PNG-compressed entries (supported since Vista)."""
    images = [png(size) for size in sizes]
    offset = 6 + 16 * len(sizes)
    directory = b""
    for size, data in zip(sizes, images):
        dim = 0 if size >= 256 else size
        directory += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<HHH", 0, 1, len(sizes)) + directory + b"".join(images))
