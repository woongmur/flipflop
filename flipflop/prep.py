"""The device-prep screen: an on-screen password, a button, and a progress effect.

The effect is decoration drawn over the real flow in phone.py. Pressing the
button does nothing until the engagement password is entered and the worker the
device hands in has checked it; the audit log and scope checks are unchanged.
"""
from __future__ import annotations

import math
import random
import time
from typing import Callable

from . import theme
from .canvas import BODY, BOLD, HEIGHT, SMALL, WIDTH, Canvas

CX, CY = WIDTH // 2, 60          # effects radiate from here, behind the card
KEY_ROWS = {
    "abc": ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm", ["Aa", "#", "SPC", "DEL", "OK"]],
    "ABC": ["1234567890", "QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM", ["Aa", "#", "SPC", "DEL", "OK"]],
    "#":   ["1234567890", "-_.:/@!?#%", "+=*()[]{}", "&$^~,;'\"", ["abc", "#", "SPC", "DEL", "OK"]],
}


class Prep:
    """os is "android" or "ios"; on_start(password) launches the device's worker."""

    busy = False

    def __init__(self, os: str, tool: str, label: str, on_start: Callable[[str], None],
                 preview: bool = False):
        self.os, self.tool, self.label, self.on_start = os, tool, label, on_start
        self.preview = preview
        self.button = "Root!" if os == "android" else "JailBreak!"
        self.accent = theme.INFECT if os == "android" else theme.FRACTURE
        self.password, self.layout, self.sel = "", "abc", (0, 0)
        self.mode = "idle"              # idle, keys, run, done, error
        self.focus = 0                  # 0 password box, 1 button
        self.percent = 0.0              # target set by the worker
        self.shown = 0.0                # eased value actually drawn
        self.lines: list[str] = []
        self.result = ""
        self._cracks = _make_cracks(label) if os == "ios" else []
        self._shards = _make_shards(label) if os == "ios" else []
        self._cells = _make_cells() if os == "android" else []
        self._t = 0.0
        self._done_t = 0.0

    # --- input ---------------------------------------------------------------

    def key(self, key: str) -> None:
        if self.mode == "keys":
            self._type(key)
        elif self.mode == "idle":
            self._idle_key(key)
        elif self.mode in ("done", "error"):
            self.mode = "closed"        # device pops the page on the next press

    def _idle_key(self, key: str) -> None:
        if key in ("up", "down"):
            self.focus ^= 1
        elif key in ("ok", "right"):
            if self.focus == 0:
                self.mode, self.sel = "keys", (0, 0)
            elif self.password:
                self.mode, self.percent, self.shown, self.lines = "run", 0.0, 0.0, []
                self.busy = True
                self.on_start(self.password)

    def _type(self, key: str) -> None:
        rows = KEY_ROWS[self.layout]
        r, c = self.sel
        if key == "back":
            self.mode = "idle"
            return
        if key in ("up", "down"):
            r = (r + (1 if key == "down" else -1)) % len(rows)
            c = min(c, len(rows[r]) - 1)
        elif key in ("left", "right"):
            c = (c + (1 if key == "right" else -1)) % len(rows[r])
        else:                            # ok
            self._press_key(rows[r][c])
        self.sel = (r, c)

    def _press_key(self, token: str) -> None:
        if token == "DEL":
            self.password = self.password[:-1]
        elif token == "OK":
            self.mode = "idle"
        elif token == "Aa":
            self.layout = "ABC" if self.layout == "abc" else "abc"
        elif token in ("#", "abc"):
            self.layout = token if token == "#" else "abc"
        elif token == "SPC":
            self.password += " "
        elif len(self.password) < 64:
            self.password += token

    # --- worker callbacks (held under the device lock) -----------------------

    def set_percent(self, value: float) -> None:
        self.percent = max(self.percent, min(100.0, value))

    def say(self, line: str) -> None:
        self.lines = (self.lines + [line])[-5:]

    def finish(self, ok: bool, text: str) -> None:
        self.percent = 100.0 if ok else self.percent
        self.result, self.mode, self.busy = text, "done" if ok else "error", False
        self._done_t = time.monotonic()

    # --- drawing -------------------------------------------------------------

    def draw(self, c: Canvas) -> None:
        c.palette = self.accent
        now = time.monotonic()
        step = min(0.05, now - self._t) if self._t else 0
        self._t = now
        if self.mode in ("run", "done"):
            self.shown += (self.percent - self.shown) * min(1.0, step * 6) + step * 2
            self.shown = min(self.shown, self.percent)
        c.box(0, 0, WIDTH, HEIGHT, 0)
        if self.os == "android":
            self._infect(c)
        else:
            self._fracture(c, now)
        if self.mode == "done":
            self._impact(c, now)
        else:
            self._card(c)
            if self.mode == "keys":
                self._keyboard(c)

    def _card(self, c: Canvas) -> None:
        w, h = 176, 78
        x, y = (WIDTH - w) // 2, 34
        c.rbox(x - 2, y - 2, w + 4, h + 4, 8, 0)
        c.rbox(x, y, w, h, 7, 3)
        c.rbox(x + 1, y + 1, w - 2, h - 2, 6, 0)
        c.text(x + 10, y + 7, self.tool, BOLD, 3)
        c.text(x + 10, y + 22, SMALL.fit(self.label, w - 20), SMALL, 2)
        # password box
        box_on = self.mode != "idle" or self.focus == 0
        c.rbox(x + 10, y + 34, w - 20, 16, 4, 3 if box_on else 2)
        c.rbox(x + 11, y + 35, w - 22, 14, 3, 0)
        shown = "•" * len(self.password) or "비밀번호"
        c.text(x + 15, y + 37, SMALL.fit(shown, w - 34), SMALL, 3 if self.password else 2)
        # button
        bx, bw = x + 10, w - 20
        on = self.mode == "idle" and self.focus == 1
        ready = bool(self.password)
        c.rbox(bx, y + 54, bw, 18, 5, 3 if (on or self.mode == "run") else 2)
        c.rbox(bx + 1, y + 55, bw - 2, 16, 4, 3 if on else (3 if self.mode == "run" else 0))
        bc = 0 if on else (2 if not ready and self.mode == "idle" else 3)
        label = f"{self.button}  {self.shown:.0f}%" if self.mode == "run" else self.button
        c.text(bx + (bw - BOLD.width(label)) // 2, y + 57, label, BOLD, bc)
        tag = "미리보기" if self.preview else ("실행 중" if self.mode == "run" else "")
        if tag:
            c.text(x + w - SMALL.width(tag) - 8, y + 7, tag, SMALL, 2)
        for i, line in enumerate(self.lines[-2:]):
            c.text(6, HEIGHT - 26 + i * 12, SMALL.fit(line, WIDTH - 12), SMALL, 3)

    def _keyboard(self, c: Canvas) -> None:
        rows = KEY_ROWS[self.layout]
        top = HEIGHT - 58
        c.box(0, top - 4, WIDTH, HEIGHT - top + 4, 0)
        c.box(0, top - 4, WIDTH, 1, 2)
        for r, row in enumerate(rows):
            n = len(row)
            cw = WIDTH // (n + 1)
            x0 = (WIDTH - cw * n) // 2
            for col, token in enumerate(row):
                x, y = x0 + col * cw, top + r * 12
                hit = (r, col) == self.sel
                if hit:
                    c.rbox(x + 1, y - 1, cw - 2, 12, 3, 3)
                c.text(x + (cw - BOLD.width(token)) // 2, y, token, BOLD, 0 if hit else 3)

    # --- the two effects -----------------------------------------------------

    def _infect(self, c: Canvas) -> None:
        frac = self.shown / 100
        reach = frac * (WIDTH + 40)
        for x, y, size, lead in self._cells:
            if x < reach:
                edge = reach - x
                level = 3 if edge > 22 else 2 if edge > 8 else (3 if lead else 1)
                c.box(x, y, size, size, level)

    def _fracture(self, c: Canvas, now: float) -> None:
        frac = self.shown / 100
        # Glass sheen: static reflection streaks so it reads as a pane before it cracks.
        for sx in (-30, 70, 170):
            c.line(sx, 0, sx + 90, HEIGHT, 1, 2)
        # Cracks spread outward from the center as the percentage climbs.
        for x1, y1, x2, y2, at, bright in self._cracks:
            if frac < at:
                continue
            grow = min(1.0, (frac - at) / 0.06)
            ex, ey = x1 + (x2 - x1) * grow, y1 + (y2 - y1) * grow
            level = 3 if bright or (frac - at) < 0.05 else 2
            c.line(x1, y1, round(ex), round(ey), level, 2 if bright else 1)
        # Past ~70% the shards outline themselves, glass about to let go.
        loosen = max(0.0, frac - 0.7) / 0.3
        if loosen > 0:
            for p0, p1, p2, cx, cy, delay, _speed, _drift in self._shards:
                if delay <= loosen:
                    c.line(*p0, *p1, 2, 1)
                    c.line(*p1, *p2, 2, 1)
                    c.line(*p2, *p0, 2, 1)

    def _impact(self, c: Canvas, now: float) -> None:
        if self.os == "android":
            for gx in range(0, WIDTH, 6):
                c.box(gx, 0, 5, HEIGHT, 3 if (gx // 6 + int(now * 20)) % 6 else 2)
            self._headline(c, "ROOTED")
            return
        # iOS: the screen is still a sheet of dark glass; it shatters and the
        # shards fall away under gravity, leaving the red behind — the escape.
        t = now - self._done_t
        c.box(0, 0, WIDTH, HEIGHT, 3)                  # red, revealed as glass clears
        if t < 0.12:                                   # the break flashes white-bright
            c.box(0, 0, WIDTH, HEIGHT, 0)
        standing = 0
        for p0, p1, p2, cx, cy, delay, speed, drift in self._shards:
            td = t - delay * 0.5
            if td <= 0:
                pts, edge = (p0, p1, p2), 1
            else:
                dy = int(260 * speed * td * td)         # accelerating fall
                dx = int(drift * td * 120)              # bursts outward, then down
                spin = int(td * 40)                     # a little tumble
                pts = tuple((x + dx + (i - 1) * spin, y + dy) for i, (x, y) in enumerate((p0, p1, p2)))
                edge = 1
            if min(q[1] for q in pts) > HEIGHT:
                continue                                # fallen off the screen
            standing += 1
            _fill_tri(c, pts, 0)                        # dark glass piece over the red
            c.line(*pts[0], *pts[1], edge, 1)
            c.line(*pts[1], *pts[2], edge, 1)
            c.line(*pts[2], *pts[0], edge, 1)
        if t > 0.3:                                     # the word burns through the red
            self._headline(c, "JAILBROKEN", bg=3, ink=0, shadow=1, settled=standing == 0)

    def _headline(self, c: Canvas, head: str, bg: int = 0, ink: int = 3, shadow: int = 1,
                  settled: bool = True) -> None:
        bar = 26
        c.box(0, CY - bar, WIDTH, bar * 2, bg)
        hx = (WIDTH - BOLD.width(head)) // 2
        c.text(hx + 1, CY - 15, head, BOLD, shadow)
        c.text(hx, CY - 16, head, BOLD, ink)
        c.text((WIDTH - SMALL.width(self.tool)) // 2, CY + 2, self.tool, SMALL, ink)
        if settled:
            hint = "아무 키나 누르면 닫힘"
            c.rbox((WIDTH - SMALL.width(hint) - 12) // 2, HEIGHT - 22, SMALL.width(hint) + 12, 14, ink, bg)
            c.text((WIDTH - SMALL.width(hint)) // 2, HEIGHT - 20, hint, SMALL, ink)

    def describe(self) -> str:
        if self.mode == "done":
            return f"{self.tool} 완료. {self.result}"
        if self.mode == "run":
            return f"{self.tool} 실행 중 {self.shown:.0f} 퍼센트. " + " ".join(self.lines[-2:])
        if self.mode == "keys":
            return f"비밀번호 입력 중, {len(self.password)}자. 선택 {KEY_ROWS[self.layout][self.sel[0]][self.sel[1]]}"
        focus = "비밀번호 입력란" if self.focus == 0 else f"{self.button} 버튼"
        return f"{self.tool} 준비. {self.label}. {'비밀번호 입력됨' if self.password else '비밀번호 필요'}. 선택: {focus}"


def _make_cells():
    rnd = random.Random(99)
    cells = []
    for y in range(0, HEIGHT, 5):
        for x in range(-40, WIDTH, 5):
            cells.append((x + rnd.randint(0, 20), y, 4, rnd.random() < 0.5))
    return cells


def _make_cracks(seed: str):
    rnd = random.Random(hash(seed) & 0xFFFF)
    segs: list[tuple] = []
    maxr = 170

    def grow(x, y, ang, steps, bright):
        for _ in range(steps):
            seglen = rnd.uniform(10, 22)
            nx, ny = x + math.cos(ang) * seglen, y + math.sin(ang) * seglen
            at = min(0.95, math.hypot(nx - CX, ny - CY) / maxr * 0.9)
            segs.append((round(x), round(y), round(nx), round(ny), at, bright))
            x, y, ang = nx, ny, ang + rnd.uniform(-0.45, 0.45)
            if rnd.random() < 0.22 and steps > 2:
                grow(x, y, ang + rnd.choice((-1, 1)) * 0.8, 3, False)

    for i in range(8):
        grow(CX, CY, i / 8 * math.tau + rnd.uniform(-0.3, 0.3), 9, i % 2 == 0)
    return segs


def _make_shards(seed: str):
    """Triangles tiling the whole screen; center ones let go first, then gravity."""
    rnd = random.Random((hash(seed) ^ 0x5A5A) & 0xFFFF)
    cols, rows = 8, 6
    vx = [[0, 0] for _ in range((cols + 1) * (rows + 1))]
    for j in range(rows + 1):
        for i in range(cols + 1):
            jit = 10
            x = i * WIDTH / cols + (0 if i in (0, cols) else rnd.uniform(-jit, jit))
            y = j * HEIGHT / rows + (0 if j in (0, rows) else rnd.uniform(-jit, jit))
            vx[j * (cols + 1) + i] = (round(x), round(y))
    maxd = math.hypot(CX, CY)
    shards = []
    for j in range(rows):
        for i in range(cols):
            a = vx[j * (cols + 1) + i]
            b = vx[j * (cols + 1) + i + 1]
            d = vx[(j + 1) * (cols + 1) + i]
            e = vx[(j + 1) * (cols + 1) + i + 1]
            for tri in ((a, b, e), (a, e, d)):
                cx = sum(p[0] for p in tri) / 3
                cy = sum(p[1] for p in tri) / 3
                delay = math.hypot(cx - CX, cy - CY) / maxd + rnd.uniform(0, 0.15)
                drift = (cx - CX) / WIDTH + rnd.uniform(-0.2, 0.2)
                shards.append((*tri, round(cx), round(cy), delay, rnd.uniform(0.8, 1.5), drift))
    return shards


def _fill_tri(c: Canvas, pts, level: int) -> None:
    (x0, y0), (x1, y1), (x2, y2) = sorted(pts, key=lambda p: p[1])
    if y2 == y0:
        return

    def span(ya, yb, xa, xb, xc, xd, y):
        t1 = 0 if yb == ya else (y - ya) / (yb - ya)
        t2 = 0 if (y2 - y0) == 0 else (y - y0) / (y2 - y0)
        c.line(round(xa + (xb - xa) * t1), y, round(xc + (xd - xc) * t2), y, level, 1)

    for y in range(max(0, y0), min(HEIGHT, y2 + 1)):
        if y < y1:
            span(y0, y1, x0, x1, x0, x2, y)
        else:
            span(y1, y2, x1, x2, x0, x2, y)
