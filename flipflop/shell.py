"""An in-device shell, so you never leave FLIPFLOP to run a tool.

Same six keys, same on-screen keyboard as the rest of the UI: type a command,
press ⇥ to complete it (one match fills in, several open a pick list), RUN to run
it. Output scrolls in its own screen. A real subprocess runs the line, so this is
not scope-checked the way a module is — every command is written to the audit log
instead, by the device. Interactive full-screen tools (vim, top) want a real
terminal; this is for the everyday ls / cat / nmap / ping kind of command.
"""
from __future__ import annotations

import functools
import os
import subprocess
from typing import Callable

from .canvas import BODY, BOLD, HEIGHT, INK, LIGHT, MID, PAPER, SMALL, WIDTH
from .pages import Page, softkey, title_bar
from .prep import KEY_ROWS


@functools.lru_cache(maxsize=8)
def _commands(path: str) -> tuple[str, ...]:
    names: set[str] = {"cd"}
    for d in path.split(os.pathsep):
        try:
            for name in os.listdir(d):
                full = os.path.join(d, name)
                if os.path.isfile(full) and os.access(full, os.X_OK):
                    names.add(name)
        except OSError:
            continue
    return tuple(sorted(names))


def complete(line: str, cwd: str) -> tuple[str | None, list[str]]:
    """Return (filled-in line or None, candidate list) for a ⇥ press.

    The first word completes against commands on PATH; a later word against files
    in `cwd`. The line is filled to the longest common prefix; the candidate list
    is for a picker when more than one remains.
    """
    head, sep, token = line.rpartition(" ")
    if sep == "":                                     # first word: a command name
        if token == "":
            return None, []
        cands = [c for c in _commands(os.environ.get("PATH", "")) if c.startswith(token)]
    else:                                             # an argument: a path in cwd
        dirpart, slash, base = token.rpartition("/")
        base_dir = os.path.expanduser(dirpart) if dirpart else cwd
        if not os.path.isabs(base_dir):
            base_dir = os.path.join(cwd, base_dir)
        try:
            names = os.listdir(base_dir)
        except OSError:
            names = []
        cands = []
        for n in sorted(names):
            if n.startswith(base):
                tail = "/" if os.path.isdir(os.path.join(base_dir, n)) else ""
                cands.append(dirpart + slash + n + tail)
    if not cands:
        return None, []
    common = os.path.commonprefix(cands)
    filled = (head + sep + common) if common and common != token else None
    return filled, cands


def run_command(cmdline: str, cwd: str) -> tuple[list[str], str]:
    """Run one command line and return (output lines, new cwd). `cd` is built in,
    since a subprocess cannot change our own directory."""
    cmdline = cmdline.strip()
    if not cmdline:
        return [], cwd
    if cmdline == "cd" or cmdline[:3] in ("cd ", "cd\t"):
        target = os.path.expanduser(cmdline[2:].strip() or "~")
        newcwd = target if os.path.isabs(target) else os.path.normpath(os.path.join(cwd, target))
        if os.path.isdir(newcwd):
            return [], newcwd
        return [f"cd: {target}: 그런 디렉터리가 없습니다"], cwd
    try:
        done = subprocess.run(cmdline, shell=True, cwd=cwd if os.path.isdir(cwd) else None,
                              capture_output=True, text=True, errors="replace", timeout=60)
    except subprocess.TimeoutExpired:
        return ["[시간 초과: 60초]"], cwd
    except OSError as exc:
        return [f"[실행 실패: {exc}]"], cwd
    out = (done.stdout + done.stderr).splitlines()
    if done.returncode != 0:
        out.append(f"[종료 코드 {done.returncode}]")
    return out[-500:], cwd


class Shell(Page):
    capture_keys = True          # owns all six keys; back steps out a level, never pops
    soft = False                 # web/desktop drives typing with a real keyboard; hide the keypad

    def __init__(self, on_exit: Callable[[], None], on_run: Callable[[str], None], cwd: str):
        self.on_exit, self.on_run, self.cwd = on_exit, on_run, cwd
        self.out = ["FLIPFLOP 셸 · 실제 명령 실행 (모듈과 달리 스코프 검사 없음)", ""]
        self.line = ""
        self.layout = "abc"
        self.sel = (0, 0)
        self.scroll = 0                       # lines hidden below the bottom, console mode
        self.history: list[str] = []
        self.mode = "keys"                    # keys | console | pick | run
        self.matches: list[str] = []
        self.msel = 0

    @property
    def busy(self) -> bool:
        return self.mode == "run"

    def _rows(self) -> list:
        base = KEY_ROWS[self.layout]
        return base[:4] + [base[4][:4] + ["⇥", "RUN"]]   # swap the "OK" key for ⇥ and RUN

    # --- input ---------------------------------------------------------------

    def key(self, key: str) -> None:
        if self.mode == "run":
            return
        if self.mode == "pick":
            self._pick_key(key)
            return
        if self.soft:                         # a real keyboard types; keys only scroll/exit/run
            if key == "back":
                self.on_exit()
            elif key == "up":
                self.scroll = min(self.scroll + 1, self._max_scroll())
            elif key == "down":
                self.scroll = max(self.scroll - 1, 0)
            elif key == "ok":
                self._execute()
            return
        if self.mode == "console":
            self._console_key(key)
        else:
            self._keys_key(key)

    def _keys_key(self, key: str) -> None:
        if key == "back":
            self.mode = "console"             # step out to the scrollback
            return
        rows = self._rows()
        r, col = self.sel
        if key in ("up", "down"):
            r = (r + (1 if key == "down" else -1)) % len(rows)
            col = min(col, len(rows[r]) - 1)
        elif key in ("left", "right"):
            col = (col + (1 if key == "right" else -1)) % len(rows[r])
        else:
            self._press(rows[r][col])
        self.sel = (r, col)

    def typed(self, s: str) -> None:          # physical keyboard (web, desktop)
        if self.mode == "console":
            self.mode = "keys"                # start typing straight from the scrollback
        if self.mode != "keys":
            return
        for ch in s:
            if ch in ("\n", "\r"):
                self._execute()
                return
            if ch == "\t":
                self._tab()
                if self.mode != "keys":       # the picker opened; stop consuming
                    return
            elif ch in ("\b", "\x7f"):
                self.line = self.line[:-1]
            elif ch.isprintable() and len(self.line) < 256:
                self.line += ch

    def _press(self, token: str) -> None:
        if token == "RUN":
            self._execute()
        elif token == "⇥":
            self._tab()
        elif token == "DEL":
            self.line = self.line[:-1]
        elif token == "Aa":
            self.layout = "ABC" if self.layout == "abc" else "abc"
        elif token in ("#", "abc"):
            self.layout = token if token == "#" else "abc"
        elif token == "SPC":
            self.line += " "
        elif len(self.line) < 256:
            self.line += token

    def _execute(self) -> None:
        cmd = self.line.strip()
        if not cmd:
            return
        self.out.append(f"$ {cmd}")
        self.history.append(cmd)
        self.line, self.scroll, self.mode = "", 0, "run"
        self.on_run(cmd)                      # the device runs it, then calls finish()

    def finish(self, lines: list[str], cwd: str) -> None:
        """Called by the device, under its lock, when the command is done."""
        self.out.extend(lines)
        self.out = self.out[-1000:]
        self.cwd, self.scroll, self.mode = cwd, 0, "keys"

    def _tab(self) -> None:
        filled, matches = complete(self.line, self.cwd)
        if filled is not None:
            self.line = filled
        if len(matches) > 1:
            self.matches, self.msel, self.mode = matches, 0, "pick"

    def _pick_key(self, key: str) -> None:
        if key == "back":
            self.mode = "keys"
        elif key in ("up", "down"):
            self.msel = (self.msel + (1 if key == "down" else -1)) % len(self.matches)
        else:
            head, sep, _ = self.line.rpartition(" ")
            self.line = (head + sep if sep else "") + self.matches[self.msel]
            self.mode = "keys"

    def _console_key(self, key: str) -> None:
        if key == "up":
            self.scroll = min(self.scroll + 1, self._max_scroll())
        elif key == "down":
            self.scroll = max(self.scroll - 1, 0)
        elif key == "back":
            self.on_exit()
        else:
            self.mode = "keys"

    # --- drawing -------------------------------------------------------------

    def _rows_shown(self) -> int:
        if self.soft:
            return 9
        return 11 if self.mode == "console" else 5

    @staticmethod
    def _wrap_line(ln: str, width: int) -> list[str]:
        """Break one output line into as many rows as it needs, by character, so
        nothing is cut off at the right edge."""
        if SMALL.width(ln) <= width:
            return [ln]
        rows, cur = [], ""
        for ch in ln:
            if SMALL.width(cur + ch) > width and cur:
                rows.append(cur)
                cur = ch
            else:
                cur += ch
        rows.append(cur)
        return rows

    def _wrapped(self) -> list[str]:
        width = WIDTH - 12
        rows: list[str] = []
        for ln in self.out:
            rows.extend(self._wrap_line(ln, width))
        return rows

    def _max_scroll(self) -> int:
        return max(0, len(self._wrapped()) - self._rows_shown())

    @staticmethod
    def _tail(font, text: str, width: int) -> str:
        """Fit by dropping from the FRONT, so the end (what you are typing) shows."""
        if font.width(text) <= width:
            return text
        while text and font.width("…" + text) > width:
            text = text[1:]
        return "…" + text

    def draw(self, c) -> None:
        title_bar(c, "셸", SMALL.fit(self.cwd, 150))
        if self.mode == "pick":
            c.text(6, 20, SMALL.fit(f"후보 {len(self.matches)}개 · 위아래 선택 · OK 적용", WIDTH - 12), SMALL, MID)
            shown = 8
            first = min(max(0, self.msel - shown + 1), max(0, len(self.matches) - shown))
            for i, m in enumerate(self.matches[first:first + shown]):
                on = first + i == self.msel
                y = 34 + i * 12
                if on:
                    c.rbox(4, y - 2, WIDTH - 8, 12, 3, INK)
                c.text(8, y, SMALL.fit(m, WIDTH - 16), SMALL, PAPER if on else INK)
            return
        shown = self._rows_shown()
        disp = self._wrapped()
        start = max(0, len(disp) - shown - self.scroll)
        y = 20
        for ln in disp[start:start + shown]:
            c.text(6, y, ln, SMALL, INK)
            y += 10
        if self.mode == "run":
            c.text(6, HEIGHT - 12, "실행 중…", SMALL, MID)
            return
        if self.soft:                         # real keyboard: prompt + hint, no on-screen keypad
            c.rbox(6, HEIGHT - 26, WIDTH - 12, 12, 3, LIGHT)
            c.text(9, HEIGHT - 24, self._tail(BODY, "$ " + self.line, WIDTH - 20), BODY, INK)
            c.text(6, HEIGHT - 12, SMALL.fit("키보드 입력 후 Enter · 위아래 스크롤 · ← 나가기", WIDTH - 12), SMALL, MID)
            return
        if self.mode == "console":
            c.text(6, HEIGHT - 12, "위아래 스크롤 · OK 입력 · ← 나가기", SMALL, MID)
            return
        c.rbox(6, 72, WIDTH - 12, 12, 3, LIGHT)
        c.text(9, 74, self._tail(BODY, "$ " + self.line, WIDTH - 20), BODY, INK)
        self._draw_keyboard(c)

    def _draw_keyboard(self, c) -> None:
        rows = self._rows()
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

    def describe(self) -> str:
        if self.mode == "pick":
            return f"자동완성 후보 {len(self.matches)}개 중 {self.matches[self.msel]}"
        if self.mode == "run":
            return "명령 실행 중"
        if self.mode == "console":
            return f"셸 출력 {len(self.out)}줄. 위아래로 스크롤, OK로 입력."
        if self.soft:
            tail = next((ln for ln in reversed(self.out) if ln.strip()), "")
            return f"셸. {tail}. 입력: {self.line or '비어 있음'}"
        r, col = self.sel
        return f"셸 입력: {self.line or '비어 있음'}. 선택 {self._rows()[r][col]}"
