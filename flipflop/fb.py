"""Linux framebuffer front end: the whole monitor or panel is the LCD."""
from __future__ import annotations

import fcntl
import mmap
import os
import select
import struct
import subprocess
import termios
import time
import tty
from pathlib import Path

from .canvas import HEIGHT, WIDTH
from .device import Device
from .theme import PALETTE

GET_VAR, PUT_VAR, GET_FIX = 0x4600, 0x4601, 0x4602
KDSETMODE, KD_TEXT, KD_GRAPHICS = 0x4B3A, 0, 1
VT_ACTIVATE, SHELL_VT = 0x5606, 2
SEQUENCES = {b"\x1b[A": "up", b"\x1b[B": "down", b"\x1b[C": "right", b"\x1b[D": "left",
             b"\r": "ok", b"\n": "ok", b" ": "ok", b"\x7f": "back", b"\x1b": "back"}


class Framebuffer:
    def __init__(self, path: str = "/dev/fb0"):
        self.fd = os.open(path, os.O_RDWR)
        self.var = bytearray(fcntl.ioctl(self.fd, GET_VAR, bytes(160)))
        fix = fcntl.ioctl(self.fd, GET_FIX, bytes(80))
        self.width, self.height = struct.unpack_from("II", self.var, 0)
        bpp = struct.unpack_from("I", self.var, 24)[0]
        if bpp not in (16, 32):
            raise OSError(f"지원하지 않는 화면 형식: {bpp}bpp")
        self.bytes = bpp // 8
        self.stride = struct.unpack_from("I", fix, 48)[0]
        self.map = mmap.mmap(self.fd, self.stride * self.height)
        self.channels = [struct.unpack_from("II", self.var, 32 + 12 * i) for i in range(3)]
        self.palette = ()
        self.set_palette(PALETTE)
        self.scale = min(self.width // WIDTH, self.height // HEIGHT)
        if not self.scale:
            raise OSError(f"화면이 {WIDTH}x{HEIGHT}보다 작습니다")

    def set_palette(self, palette) -> None:
        """Rebuild the level→pixel table when a page uses its own colors."""
        self.colors = []
        for color in palette:
            value = 0
            for i, (offset, length) in enumerate(self.channels):
                value |= int(color[1 + 2 * i:3 + 2 * i], 16) >> (8 - length) << offset
            self.colors.append(value.to_bytes(self.bytes, "little"))
        self.palette = tuple(palette)

    def activate(self) -> None:
        """Take the display back after another console used it."""
        struct.pack_into("I", self.var, 84, 128)  # FB_ACTIVATE_FORCE
        fcntl.ioctl(self.fd, PUT_VAR, bytes(self.var))
        self.map[:] = bytes(len(self.map))

    def show(self, pixels: bytes) -> None:
        wide = [c * self.scale for c in self.colors]
        left = (self.width - WIDTH * self.scale) // 2 * self.bytes
        top = (self.height - HEIGHT * self.scale) // 2
        for y in range(HEIGHT):
            row = b"".join([wide[p] for p in pixels[y * WIDTH:(y + 1) * WIDTH]])
            for n in range(self.scale):
                at = (top + y * self.scale + n) * self.stride + left
                self.map[at:at + len(row)] = row


def _active_vt() -> str:
    return Path("/sys/class/tty/tty0/active").read_text().strip()


def _lend_console(screen: Framebuffer, saved, cmd: list[str]) -> int:
    """Give the terminal to an interactive tool (palera1n), then take it back.
    The UI's own VT drops to text so the tool's TUI, rootful choice and DFU
    prompts are visible; a key press returns to the graphics UI afterwards."""
    fcntl.ioctl(0, KDSETMODE, KD_TEXT)
    termios.tcsetattr(0, termios.TCSANOW, saved)                 # cooked, so the tool can read input
    os.write(1, "\x1b[2J\x1b[H\r\n=== FLIPFLOP: 외부 도구 실행 ===\r\n".encode())
    os.write(1, f"$ {' '.join(cmd)}\r\n\r\n".encode())
    try:
        code = subprocess.run(cmd, stdin=0, stdout=1, stderr=2).returncode
    except OSError as exc:
        os.write(2, f"{exc}\r\n".encode())
        code = 255
    os.write(1, f"\r\n[코드 {code}] 아무 키나 누르면 FLIPFLOP으로 돌아갑니다 ".encode())
    try:
        os.read(0, 16)
    except OSError:
        pass
    tty.setraw(0)
    fcntl.ioctl(0, KDSETMODE, KD_GRAPHICS)
    screen.activate()
    return code


def run(device: Device) -> None:
    """Must own a virtual terminal. F2 or q switches to the shell on tty2."""
    screen = Framebuffer()
    mine = os.path.basename(os.ttyname(0))
    saved = termios.tcgetattr(0)
    shown = None
    device.enable_console()         # interactive tools may borrow this terminal
    try:
        tty.setraw(0)
        while True:
            req = device.console_pending()
            if req is not None:     # a step wants the terminal (e.g. palera1n)
                req["code"] = _lend_console(screen, saved, req["cmd"])
                req["event"].set()
                shown = None
                continue
            if _active_vt() != mine:
                shown = None
            else:
                canvas = device.frame()
                pixels = bytes(canvas.pixels)
                if canvas.palette != screen.palette:
                    screen.set_palette(canvas.palette)
                    shown = None
                if shown is None:
                    fcntl.ioctl(0, KDSETMODE, KD_GRAPHICS)
                    screen.activate()
                if pixels != shown:
                    screen.show(pixels)
                    shown = pixels
            if not select.select([0], [], [], 0.1 if device.busy else 0.4)[0]:
                continue
            data = os.read(0, 64)
            if data in (b"q", b"\x1b[[B"):
                # The kernel ignores switches away from a console in graphics mode.
                fcntl.ioctl(0, KDSETMODE, KD_TEXT)
                fcntl.ioctl(0, VT_ACTIVATE, SHELL_VT)
                for _ in range(20):  # the switch happens in the background
                    if _active_vt() != mine:
                        break
                    time.sleep(0.05)
                shown = None
                continue
            while data:
                seq = data[:3] if data[:2] == b"\x1b[" else data[:1]
                data = data[len(seq):]
                if seq in SEQUENCES:
                    device.press(SEQUENCES[seq])
    finally:
        fcntl.ioctl(0, KDSETMODE, KD_TEXT)
        termios.tcsetattr(0, termios.TCSANOW, saved)
