"""BadUSB / HID payload runner — the device acts as a USB keyboard (Pi build).

For authorized physical-access engagements: when plugged into a target, FLIPFLOP
can present itself as a USB HID keyboard and type a payload (DuckyScript-style:
STRING / ENTER / GUI r / CTRL ALT DELETE / DELAY …). Writing keystrokes goes to a
``/dev/hidg0`` gadget set up through the kernel's USB gadget (configfs); see
docs/badusb.md. No Python dependency beyond the stdlib.

Authorized targets only, and the device logs every run. Ship only benign demo
payloads here; put engagement-specific ones in the engagement folder.
"""
from __future__ import annotations

import glob
import os
import time


class BadUsbError(Exception):
    """No HID gadget, or writing the report failed."""


# char -> (modifier, HID usage id), US layout. modifier: 0x02 = Left-Shift.
_KEYS: dict[str, tuple[int, int]] = {}
for _i, _c in enumerate("abcdefghijklmnopqrstuvwxyz"):
    _KEYS[_c] = (0, 0x04 + _i)
    _KEYS[_c.upper()] = (0x02, 0x04 + _i)
for _i, _c in enumerate("1234567890"):
    _KEYS[_c] = (0, 0x1E + _i)
for _i, _c in enumerate("!@#$%^&*()"):
    _KEYS[_c] = (0x02, 0x1E + _i)
_KEYS.update({
    " ": (0, 0x2C), "\n": (0, 0x28), "\t": (0, 0x2B),
    "-": (0, 0x2D), "_": (0x02, 0x2D), "=": (0, 0x2E), "+": (0x02, 0x2E),
    "[": (0, 0x2F), "{": (0x02, 0x2F), "]": (0, 0x30), "}": (0x02, 0x30),
    "\\": (0, 0x31), "|": (0x02, 0x31), ";": (0, 0x33), ":": (0x02, 0x33),
    "'": (0, 0x34), '"': (0x02, 0x34), "`": (0, 0x35), "~": (0x02, 0x35),
    ",": (0, 0x36), "<": (0x02, 0x36), ".": (0, 0x37), ">": (0x02, 0x37),
    "/": (0, 0x38), "?": (0x02, 0x38),
})

_MODS = {"CTRL": 0x01, "CONTROL": 0x01, "SHIFT": 0x02, "ALT": 0x04,
         "GUI": 0x08, "WINDOWS": 0x08, "WIN": 0x08, "COMMAND": 0x08, "META": 0x08}

_NAMED = {"ENTER": 0x28, "RETURN": 0x28, "ESC": 0x29, "ESCAPE": 0x29, "TAB": 0x2B,
          "SPACE": 0x2C, "BACKSPACE": 0x2A, "DELETE": 0x4C, "DEL": 0x4C,
          "UP": 0x52, "DOWN": 0x51, "LEFT": 0x50, "RIGHT": 0x4F, "HOME": 0x4A,
          "END": 0x4D, "INSERT": 0x49, "PAGEUP": 0x4B, "PAGEDOWN": 0x4E,
          "CAPSLOCK": 0x39, "PRINTSCREEN": 0x46}
for _n in range(1, 13):
    _NAMED[f"F{_n}"] = 0x39 + _n

_RELEASE = bytes(8)


def _press(mod: int, keycode: int) -> bytes:
    return bytes([mod & 0xFF, 0, keycode & 0xFF, 0, 0, 0, 0, 0])


def _combo(line: str) -> tuple[int, int]:
    """A modifier-combo line like 'GUI r' or 'CTRL ALT DELETE' -> (mod, keycode)."""
    mod, keycode = 0, 0
    for tok in line.split():
        up = tok.upper()
        if up in _MODS:
            mod |= _MODS[up]
        elif up in _NAMED:
            keycode = _NAMED[up]
        elif len(tok) == 1 and tok in _KEYS:
            m, keycode = _KEYS[tok]
            mod |= m
    return mod, keycode


def compile_payload(text: str) -> list:
    """Compile a DuckyScript-ish payload to a list of ('report', 8 bytes) and
    ('delay', seconds) ops — pure, so it can be tested without a device."""
    ops: list = []
    for raw in text.splitlines():
        line = raw.rstrip("\r\n")
        cmd, _, arg = line.partition(" ")
        up = cmd.upper()
        if not line.strip() or up in ("REM", "#", "//"):
            continue
        if up == "STRING":
            for ch in arg:
                if ch in _KEYS:
                    mod, kc = _KEYS[ch]
                    ops.append(("report", _press(mod, kc)))
                    ops.append(("report", _RELEASE))
        elif up == "DELAY":
            try:
                ops.append(("delay", max(0, int(arg)) / 1000))
            except ValueError:
                pass
        else:
            mod, kc = _combo(line)
            if mod or kc:
                ops.append(("report", _press(mod, kc)))
                ops.append(("report", _RELEASE))
    return ops


def gadget(path: str = "/dev/hidg0") -> bool:
    return os.path.exists(path)


def available() -> bool:
    return gadget()


def list_payloads(extra_dir: str | None = None) -> list[str]:
    """Built-in payloads shipped with FLIPFLOP, plus any .txt in `extra_dir`."""
    here = os.path.join(os.path.dirname(__file__), "payloads")
    found = glob.glob(os.path.join(here, "*.txt"))
    if extra_dir:
        found += glob.glob(os.path.join(extra_dir, "*.txt"))
    return sorted(found)


def run_payload(text: str, hidg: str = "/dev/hidg0") -> int:
    """Type `text` (a payload) over the USB HID gadget. Returns the keystroke
    count. Authorized targets only; the caller logs it."""
    if not gadget(hidg):
        raise BadUsbError("USB HID 가젯(/dev/hidg0)이 없습니다 — Pi를 USB 가젯으로 설정하세요.")
    ops = compile_payload(text)
    try:
        fd = os.open(hidg, os.O_WRONLY)
    except OSError as exc:
        raise BadUsbError(str(exc)) from None
    keys = 0
    try:
        for kind, val in ops:
            if kind == "delay":
                time.sleep(val)
            else:
                os.write(fd, val)
                if val != _RELEASE:
                    keys += 1
                time.sleep(0.005)
    except OSError as exc:
        raise BadUsbError(str(exc)) from None
    finally:
        os.close(fd)
    return keys
