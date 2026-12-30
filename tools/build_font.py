#!/usr/bin/env python3
"""Pack a BDF font into the fixed-record format read by flipflop/canvas.py.

python3 tools/build_font.py Galmuri11.bdf flipflop/fonts/body.bin
(BDF files come from the `galmuri` npm package, SIL OFL 1.1)
"""
import struct
import sys
import zlib


def wanted(cp):  # Latin, punctuation, arrows, Hangul jamo and syllables
    return 0x20 <= cp < 0x250 or 0x2010 <= cp < 0x2200 or 0x3130 <= cp < 0x3190 or 0xAC00 <= cp < 0xD7A4


def main(src, dst):
    glyphs, ascent, cp = {}, 0, None
    lines = iter(open(src, encoding="utf-8"))
    for line in lines:
        word, *args = line.split() or [""]
        if word == "FONT_ASCENT":
            ascent = int(args[0])
        elif word == "ENCODING":
            cp = int(args[0])
        elif word == "DWIDTH":
            advance = int(args[0])
        elif word == "BBX":
            w, h, x, y = map(int, args)
        elif word == "BITMAP":
            rows = [int(next(lines), 16) << (16 - (w + 7) // 8 * 8) if w <= 16 else 0 for _ in range(h)]
            if wanted(cp) and w <= 16 and h <= 16:
                glyphs[cp] = struct.pack(">H4b16H", cp, advance, h, x, ascent - y - h, *rows, *[0] * (16 - h))
    data = struct.pack(">BH", ascent, len(glyphs)) + b"".join(glyphs[c] for c in sorted(glyphs))
    open(dst, "wb").write(zlib.compress(data, 9))
    print(dst, len(glyphs), "glyphs")


main(*sys.argv[1:])
