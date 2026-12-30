"""256x144 grayscale canvas shared by every screen the project draws on."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

WIDTH, HEIGHT = 256, 144
# Levels: 0 is the lit background, 3 is full ink.
PAPER, LIGHT, MID, INK = range(4)
PALETTE = ("#35e0c2", "#27a994", "#1a7265", "#071c19")  # what each level looks like
_RECORD = struct.Struct(">H4b16H")


class Font:
    def __init__(self, name: str, lift: int):
        data = zlib.decompress((Path(__file__).parent / "fonts" / f"{name}.bin").read_bytes())
        _, self._count = struct.unpack_from(">BH", data)
        self._data, self._cache = data, {}
        self._lift = lift  # empty rows the font leaves above its letters

    def glyph(self, char: str):
        """(advance, height, x offset, y offset, rows)"""
        if char not in self._cache:
            self._cache[char] = self._find(ord(char)) or self._find(ord("?"))
        return self._cache[char]

    def _find(self, cp: int):
        lo, hi = 0, self._count
        while lo < hi:
            mid = (lo + hi) // 2
            rec = _RECORD.unpack_from(self._data, 3 + mid * _RECORD.size)
            if rec[0] == cp:
                return rec[1], rec[2], rec[3], rec[4] - self._lift, rec[5:5 + rec[2]]
            lo, hi = (mid + 1, hi) if rec[0] < cp else (lo, mid)
        return None

    def width(self, text: str) -> int:
        return sum(self.glyph(c)[0] for c in text)

    def fit(self, text: str, width: int) -> str:
        if self.width(text) <= width:
            return text
        while text and self.width(text + "…") > width:
            text = text[:-1]
        return text.rstrip() + "…"

    def wrap(self, text: str, width: int) -> list[str]:
        rows, row = [], ""
        for word in text.split():
            joined = f"{row} {word}" if row else word
            if self.width(joined) <= width:
                row = joined
                continue
            if row:
                rows.append(row)
            row = ""
            for char in word:  # split words longer than a whole row
                if self.width(row + char) > width:
                    rows.append(row)
                    row = ""
                row += char
        return rows + [row]


BODY, BOLD, SMALL = Font("body", 2), Font("bold", 2), Font("small", 2)


class Canvas:
    def __init__(self):
        self.pixels = bytearray(WIDTH * HEIGHT)
        self.clip = (0, HEIGHT)
        self.palette = PALETTE  # a page may swap this for its own four colors

    def dot(self, x: int, y: int, level: int = INK) -> None:
        if 0 <= x < WIDTH and self.clip[0] <= y < self.clip[1]:
            self.pixels[y * WIDTH + x] = level

    def box(self, x: int, y: int, w: int, h: int, level: int = INK) -> None:
        x0, x1 = max(x, 0), min(x + w, WIDTH)
        if x1 > x0:
            for row in range(max(y, self.clip[0]), min(y + h, self.clip[1])):
                self.pixels[row * WIDTH + x0:row * WIDTH + x1] = bytes([level]) * (x1 - x0)

    def line(self, x1: int, y1: int, x2: int, y2: int, level: int = INK, width: int = 1) -> None:
        dx, dy = abs(x2 - x1), -abs(y2 - y1)
        sx, sy = (1 if x1 < x2 else -1), (1 if y1 < y2 else -1)
        err = dx + dy
        while True:
            if width == 1:
                self.dot(x1, y1, level)
            else:
                self.box(x1 - width // 2, y1 - width // 2, width, width, level)
            if x1 == x2 and y1 == y2:
                return
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x1 += sx
            if e2 <= dx:
                err += dx
                y1 += sy

    def rbox(self, x: int, y: int, w: int, h: int, r: int, level: int = INK) -> None:
        """Filled box with rounded corners."""
        for i in range(h):
            d = r - min(i, h - 1 - i) - 0.5
            cut = round(r - (r * r - d * d) ** 0.5) if d > 0 else 0
            self.box(x + cut, y + i, w - 2 * cut, 1, level)

    def text(self, x: int, y: int, text: str, font: Font = BODY, level: int = INK) -> int:
        for char in text:
            advance, _, dx, dy, rows = font.glyph(char)
            self.bitmap(x + dx, y + dy, rows, level)
            x += advance
        return x

    def bitmap(self, x: int, y: int, rows, level: int = INK) -> None:
        """Rows are 16-bit integers, most significant bit on the left."""
        for i, bits in enumerate(rows, y):
            if self.clip[0] <= i < self.clip[1]:
                for col in range(16):
                    if bits & 0x8000 >> col and 0 <= x + col < WIDTH:
                        self.pixels[i * WIDTH + x + col] = level

    def packed(self) -> bytes:
        """Two bits per pixel, first pixel in the high bits."""
        p = self.pixels
        return bytes(a << 6 | b << 4 | c << 2 | d for a, b, c, d in zip(p[::4], p[1::4], p[2::4], p[3::4]))
