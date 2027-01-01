"""Screens. Each page draws itself and reacts to six keys."""
from __future__ import annotations

import time
from typing import Callable

from .canvas import BODY, BOLD, HEIGHT, INK, LIGHT, MID, PAPER, SMALL, WIDTH, Canvas
from .icons import ICONS
from .prep import KEY_ROWS      # the same on-screen keyboard used for passwords

BAR = 15                    # title bar height
FOOT = HEIGHT - 15          # softkey area
ARROWS = {"left": [0x0800, 0x1800, 0x3800, 0x7800, 0x3800, 0x1800, 0x0800],
          "down": [0x0000, 0xFE00, 0x7C00, 0x3800, 0x1000, 0x0000],
          "ok": [0x0000, 0x3800, 0x7C00, 0x7C00, 0x7C00, 0x3800]}
LEVELS = {"high": 3, "medium": 2, "low": 1, "info": 0}


def icon_scaled(c: Canvas, x: int, y: int, rows, level: int = INK, scale: int = 2) -> None:
    """Draw a 15x15 icon bitmap enlarged `scale`x (each set bit becomes a block)."""
    for i, bits in enumerate(rows):
        yy = y + i * scale
        for col in range(15):
            if bits & (0x8000 >> col):
                c.box(x + col * scale, yy, scale, scale, level)


def title_bar(c: Canvas, title: str, right: str = "") -> None:
    c.box(0, 0, WIDTH, BAR)
    c.text(6, 0, BOLD.fit(title, 170), BOLD, PAPER)
    c.text(WIDTH - 6 - SMALL.width(right), 2, right, SMALL, PAPER)


def softkey(c: Canvas, glyph: str, label: str, side: str) -> None:
    """Tab growing out of the bottom edge, naming what a button does."""
    w = SMALL.width(label) + 25
    x = {"left": 0, "center": (WIDTH - w) // 2, "right": WIDTH - w}[side]
    for i in range(13):
        grow = min(i, 3) - 3
        left, right = (0 if side == "left" else -grow), (0 if side == "right" else -grow)
        c.box(x + left, HEIGHT - 13 + i, w - left - right, 1)
    c.bitmap(x + 7, HEIGHT - 10, ARROWS[glyph], PAPER)
    c.text(x + 18, HEIGHT - 11, label, SMALL, PAPER)


def scrollbar(c: Canvas, top: int, bottom: int, first: int, shown: int, total: int) -> None:
    if total <= shown:
        return
    height = bottom - top
    for y in range(top, bottom, 3):
        c.box(WIDTH - 4, y, 1, 1, MID)
    size = max(8, height * shown // total)
    c.box(WIDTH - 5, top + (height - size) * first // (total - shown), 3, size)


def severity(c: Canvas, x: int, y: int, name: str, level: int) -> None:
    """Rising bars: three for high, none filled for info."""
    for i in range(3):
        h = 4 + i * 3
        c.box(x + i * 4, y + 10 - h, 3, h, level if i < LEVELS[name] else (MID if level == PAPER else LIGHT))


class Page:
    busy = False

    def key(self, key: str) -> None: ...
    def draw(self, c: Canvas) -> None: ...
    def describe(self) -> str: ...


class Home(Page):
    """A flip-flop holds 0 or 1. So does this screen."""
    MODES = (("ZERO", "무선 · 카드 · USB"), ("ONE", "네트워크 · 웹 · TLS"))

    def __init__(self, open_mode: Callable[[int], None], open_menu: Callable[[], None],
                 oscillate: Callable[[], None]):
        self.state, self._mode, self._menu, self._oscillate = 0, open_mode, open_menu, oscillate
        self._flips: list[float] = []
        self.project = self.status = ""

    def key(self, key):
        if key in ("left", "right"):
            flipped, self.state = self.state != int(key == "right"), int(key == "right")
            now = time.monotonic()
            self._flips = [t for t in self._flips if now - t < 4] + [now] * flipped
            if len(self._flips) >= 8:
                self._flips = []
                self._oscillate()
        elif key == "ok":
            self._mode(self.state)
        elif key in ("down", "up"):
            self._menu()

    def draw(self, c):
        c.text(6, 2, BODY.fit(self.project, 160), BODY)
        c.text(WIDTH - 6 - SMALL.width(self.status), 4, self.status, SMALL)
        for i, (name, about) in enumerate(self.MODES):
            on = i == self.state
            x, y, w, h = 4 + i * 126, 18, 122, 107
            c.rbox(x, y, w, h, 6, INK if on else MID)
            if not on:
                c.rbox(x + 1, y + 1, w - 2, h - 2, 5, PAPER)
            fg, bg = (PAPER, INK) if on else (MID, PAPER)
            mid = x + w // 2
            if i == 0:
                c.rbox(mid - 19, y + 11, 38, 54, 19, fg)
                c.rbox(mid - 8, y + 22, 16, 32, 8, bg)
            else:
                c.box(mid - 5, y + 11, 11, 54, fg)
                for n in range(11):  # flag of the numeral
                    c.box(mid - 5 - n, y + 11 + n, n, 11, fg)
            c.text(mid - BOLD.width(name) // 2, y + 72, name, BOLD, fg)
            c.text(mid - SMALL.width(about) // 2, y + 88, about, SMALL, fg)
        softkey(c, "down", "메뉴", "left")
        softkey(c, "ok", "열기", "right")

    def describe(self):
        return f"{self.project}, {self.status}. 선택: {' '.join(self.MODES[self.state])}"


class List(Page):
    """items: (icon or severity, label, note, action)"""
    ROW, SHOWN = 30, 4

    def __init__(self, title: str, items: list[tuple], right: str = ""):
        self.title, self.items, self.right = title, items, right
        self.pos = self.first = 0

    def key(self, key):
        if key in ("up", "down"):
            self.pos = (self.pos + (1 if key == "down" else -1)) % len(self.items)
            self.first = min(max(self.first, self.pos - self.SHOWN + 1), self.pos)
        elif key in ("ok", "right"):
            self.items[self.pos][3]()

    def draw(self, c):
        title_bar(c, self.title, self.right)
        width = WIDTH - (12 if len(self.items) > self.SHOWN else 6)
        for n, (mark, label, note, _) in enumerate(self.items[self.first:self.first + self.SHOWN]):
            on = self.first + n == self.pos
            y = BAR + 2 + n * (self.ROW + 2)
            if on:
                c.rbox(3, y, width, self.ROW, 5)
            fg = PAPER if on else INK
            if mark in LEVELS:
                severity(c, 11, y + 10, mark, fg)
            else:
                c.bitmap(9, y + 7, ICONS[mark], fg)
            font = BOLD if on else BODY
            c.text(32, y + (3 if note else 9), font.fit(label, width - 38), font, fg)
            if note:
                c.text(32, y + 17, SMALL.fit(note, width - 38), SMALL, LIGHT if on else MID)
        scrollbar(c, BAR + 4, HEIGHT - 4, self.first, self.SHOWN, len(self.items))

    def describe(self):
        _, label, note, _ = self.items[self.pos]
        return f"{self.title} {self.right}. {self.pos + 1}/{len(self.items)} {label}. {note}"


class Grid(Page):
    """Icon-tile launcher, M5shark style. items: (icon, label, note, action).
    Arrows move the selection, OK opens it, back (or left at the first column)
    leaves. It owns every key, so the device routes them all here."""
    capture_keys = True
    COLS, VIS = 2, 2          # two big tiles across, M5shark-style

    def __init__(self, title: str, items: list[tuple], on_back: Callable[[], None], right: str = ""):
        self.title, self.items, self.on_back, self.right = title, items, on_back, right
        self.pos = 0

    def key(self, key):
        n, col = len(self.items), self.pos % self.COLS
        if key == "back":
            self.on_back()
        elif key == "ok":
            self.items[self.pos][3]()
        elif key == "left":
            self.on_back() if col == 0 else setattr(self, "pos", self.pos - 1)
        elif key == "right":
            self.pos = min(self.pos + 1, n - 1)
        elif key == "up":
            self.pos = max(self.pos - self.COLS, 0)
        elif key == "down":
            self.pos = min(self.pos + self.COLS, n - 1)

    def draw(self, c):
        title_bar(c, self.title, self.right)
        n = len(self.items)
        rows_total = (n + self.COLS - 1) // self.COLS
        cur_row = self.pos // self.COLS
        first = min(max(0, cur_row - self.VIS + 1), max(0, rows_total - self.VIS))
        cell_w = (WIDTH - 6) // self.COLS
        top = BAR + 3
        cell_h = (HEIGHT - top - 3) // self.VIS
        for idx in range(first * self.COLS, min(n, (first + self.VIS) * self.COLS)):
            r, col = divmod(idx, self.COLS)
            icon, label = self.items[idx][0], self.items[idx][1]
            x = 3 + col * cell_w + 3
            y = top + (r - first) * cell_h + 2
            w, h = cell_w - 6, cell_h - 5
            on = idx == self.pos
            if on:
                c.rbox(x, y, w, h, 7)
            else:
                c.rbox(x, y, w, h, 7, MID)
                c.rbox(x + 1, y + 1, w - 2, h - 2, 6, PAPER)
            fg = PAPER if on else INK
            icon_scaled(c, x + (w - 30) // 2, y + 8, ICONS[icon], fg)
            lab = SMALL.fit(label, w - 4)
            c.text(x + (w - SMALL.width(lab)) // 2, y + h - 14, lab, SMALL, fg)
        if rows_total > self.VIS:
            scrollbar(c, top, HEIGHT - 3, first, self.VIS, rows_total)

    def describe(self):
        label = self.items[self.pos][1]
        return f"{self.title} {self.right}. {self.pos + 1}/{len(self.items)} {label}"


class Text(Page):
    """rows: (style, text); style is "head", "label" or "body"."""

    def __init__(self, title: str, rows: list[tuple[str, str]], right: str = ""):
        self.title, self.right, self.rows, self.offset = title, right, rows, 0
        self._lines: list[tuple[str, str, int]] = []
        y = 0
        for style, text in rows:
            font = BOLD if style == "head" else SMALL if style == "label" else BODY
            y += 5 if style == "label" and y else 0
            for line in font.wrap(text, WIDTH - 22):
                self._lines.append((style, line, y))
                y += 14
            y += 2
        self._height = y
        self._max = max(0, y - (HEIGHT - BAR - 8))

    def key(self, key):
        if key in ("up", "down"):
            self.offset = min(max(self.offset + (28 if key == "down" else -28), 0), self._max)

    def draw(self, c):
        c.clip = (BAR + 1, HEIGHT)
        for style, line, y in self._lines:
            y += BAR + 5 - self.offset
            if style == "label":
                c.rbox(8, y, SMALL.width(line) + 8, 12, 3)
                c.text(12, y + 1, line, SMALL, PAPER)
            else:
                c.text(8, y, line, BOLD if style == "head" else BODY)
        c.clip = (0, HEIGHT)
        title_bar(c, self.title, self.right)
        view = HEIGHT - BAR - 8
        scrollbar(c, BAR + 4, HEIGHT - 4, self.offset, view, max(self._height, view))

    def describe(self):
        return f"{self.title}. " + " ".join(t for _, t in self.rows)


class Notice(Page):
    def __init__(self, title: str, icon: str, head: str, body: str):
        self.title, self.icon, self.head, self.body = title, icon, head, body

    def draw(self, c):
        title_bar(c, self.title)
        c.rbox(14, 40, 33, 33, 8)
        c.bitmap(23, 49, ICONS[self.icon], PAPER)
        y = 42
        for font, text in ((BOLD, self.head), (BODY, self.body)):
            for line in font.wrap(text, WIDTH - 74):
                c.text(60, y, line, font)
                y += 14
            y += 3
        softkey(c, "left", "뒤로", "left")

    def describe(self):
        return f"{self.title}. {self.head}. {self.body}"


class Entry(Page):
    """On-screen keyboard text entry. Arrows move the cursor, OK presses the key
    under it; the "OK" key submits and back cancels. It only knows strings, so it
    is reused for the authorized-IP box and, later, the shell prompt."""
    capture_keys = True
    soft = False                 # web/desktop drives typing with a real keyboard; hide the keypad

    def __init__(self, title: str, prompt: str, on_submit: Callable[[str], None],
                 on_cancel: Callable[[], None], text: str = ""):
        self.title, self.prompt = title, prompt
        self.on_submit, self.on_cancel = on_submit, on_cancel
        self.text, self.layout, self.sel = text, "abc", (0, 0)

    def key(self, key):
        if key == "back":
            self.on_cancel()
            return
        if self.soft:                         # a real keyboard types; OK submits
            if key == "ok":
                self.on_submit(self.text.strip())
            return
        rows = KEY_ROWS[self.layout]
        r, col = self.sel
        if key in ("up", "down"):
            r = (r + (1 if key == "down" else -1)) % len(rows)
            col = min(col, len(rows[r]) - 1)
        elif key in ("left", "right"):
            col = (col + (1 if key == "right" else -1)) % len(rows[r])
        else:
            self._press(rows[r][col])
        self.sel = (r, col)

    def typed(self, s):                       # physical keyboard (web, desktop)
        for ch in s:
            if ch in ("\n", "\r"):
                self.on_submit(self.text.strip())
                return
            if ch in ("\b", "\x7f"):
                self.text = self.text[:-1]
            elif ch.isprintable() and len(self.text) < 128:
                self.text += ch

    def _press(self, token):
        if token == "OK":
            self.on_submit(self.text.strip())
        elif token == "DEL":
            self.text = self.text[:-1]
        elif token == "Aa":
            self.layout = "ABC" if self.layout == "abc" else "abc"
        elif token in ("#", "abc"):
            self.layout = token if token == "#" else "abc"
        elif token == "SPC":
            self.text += " "
        elif len(self.text) < 128:
            self.text += token

    def draw(self, c):
        title_bar(c, self.title, "")
        c.text(6, 22, SMALL.fit(self.prompt, WIDTH - 12), SMALL, MID)
        c.rbox(6, 32, WIDTH - 12, 16, 3, LIGHT)
        c.text(10, 36, BODY.fit(self.text or "입력하세요", WIDTH - 20), BODY, INK if self.text else MID)
        if self.soft:                         # real keyboard: no on-screen keypad
            c.text(6, 62, SMALL.fit("키보드로 입력하고 Enter · ← 취소", WIDTH - 12), SMALL, MID)
            return
        rows = KEY_ROWS[self.layout]
        top = HEIGHT - 58
        c.box(0, top - 4, WIDTH, HEIGHT - top + 4, PAPER)
        c.box(0, top - 4, WIDTH, 1, MID)
        for ri, row in enumerate(rows):
            n = len(row)
            cw = WIDTH // (n + 1)
            x0 = (WIDTH - cw * n) // 2
            for col, token in enumerate(row):
                x, y = x0 + col * cw, top + ri * 12
                hit = (ri, col) == self.sel
                if hit:
                    c.rbox(x + 1, y - 1, cw - 2, 12, 3, INK)
                c.text(x + (cw - BOLD.width(token)) // 2, y, token, BOLD, PAPER if hit else INK)

    def describe(self):
        r, col = self.sel
        return f"{self.title}. 입력: {self.text or '비어 있음'}. 선택 {KEY_ROWS[self.layout][r][col]}"


class Running(Page):
    busy = True

    def __init__(self, title: str, target: str):
        self.title, self.target = title, target
        self.found, self._start = 0, time.monotonic()

    def draw(self, c):
        elapsed = time.monotonic() - self._start
        title_bar(c, self.title, f"{int(elapsed)}초")
        c.text(12, 34, "실행 중", BOLD)
        c.text(12, 50, BODY.fit(self.target, WIDTH - 24))
        c.rbox(12, 74, WIDTH - 24, 12, 4)
        c.rbox(14, 76, WIDTH - 28, 8, 3, PAPER)
        span = WIDTH - 32 - 44
        at = int(elapsed * 90) % (2 * span)
        c.rbox(16 + min(at, 2 * span - at), 78, 44, 4, 2)
        c.text(12, 96, f"{self.found}건")

    def describe(self):
        return f"{self.title} 실행 중. {self.target}"


class Glitch(Page):
    """Flip fast enough and the circuit oscillates. Decoration only."""

    def draw(self, c):
        c.box(0, 0, WIDTH, HEIGHT)
        high = False
        for x in range(0, WIDTH, 16):
            top, bottom = 24, 52
            c.box(x, top if high else bottom, 17, 2, PAPER)
            c.box(x, top, 2, bottom - top + 2, PAPER)
            high = not high
        c.text(12, 70, "0과 1 사이에서 발진 중", BOLD, PAPER)
        c.text(12, 92, "$ make me a sandwich", BODY, LIGHT)
        c.text(12, 106, "$ sudo make me a sandwich", BODY, PAPER)
        c.text(12, 124, "Okay.", BOLD, PAPER)

    def describe(self):
        return "0과 1 사이에서 발진 중. sudo make me a sandwich. Okay."
