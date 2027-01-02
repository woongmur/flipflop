"""Serial / UART console for embedded targets, for the PC and Pi builds.

Connect to a device's debug UART or an RS232 port through a USB-serial adapter
(it shows up as /dev/ttyUSB0 etc.) and: list ports, auto-detect the baud rate,
capture the boot log, and send a command. Pure stdlib termios — the same plumbing
the 125 kHz reader already uses.

Reading a console is passive recon; sending a command acts on the target, so do
it only on devices you are authorized to test. The caller logs it.

    ⚠ TTL UART headers are 3.3 V — a USB-TTL adapter (or the Pi UART) is fine.
      True RS232 (±12 V, DB9) needs a USB-RS232 adapter with a level shifter;
      never wire ±12 V straight to GPIO.
"""
from __future__ import annotations

import glob
import os
import time

# Standard POSIX baud rates, ordered by how often they turn up in the field.
# 4800 is the NMEA 0183 marine standard; 2400/1200 show up on old industrial gear.
COMMON_BAUDS = [115200, 9600, 57600, 38400, 19200, 4800, 2400, 1200, 230400, 460800]


class SerialError(Exception):
    """No port, or the port could not be opened/configured."""


def ports() -> list[str]:
    """Candidate serial devices present right now."""
    pats = ["/dev/ttyUSB*", "/dev/ttyACM*", "/dev/ttyAMA*", "/dev/serial0",
            "/dev/ttyS0", "/dev/ttyS1"]
    found: list[str] = []
    for pat in pats:
        found += glob.glob(pat)
    return sorted(dict.fromkeys(p for p in found if os.path.exists(p)))


def available() -> bool:
    return bool(ports())


def _baud(rate: int) -> int:
    const = getattr(__import__("termios"), f"B{rate}", None)
    if const is None:
        raise SerialError(f"지원하지 않는 보드레이트: {rate}")
    return const


def _open(dev: str, rate: int, write: bool = False) -> int:
    import termios
    flags = (os.O_RDWR if write else os.O_RDONLY) | os.O_NONBLOCK | getattr(os, "O_NOCTTY", 0)
    try:
        fd = os.open(dev, flags)
    except OSError as exc:
        raise SerialError(f"{dev} 열기 실패: {exc}") from None
    try:
        a = termios.tcgetattr(fd)
        a[0] = termios.IGNPAR                                   # iflag
        a[1] = 0                                                # oflag
        a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL     # cflag: 8N1
        a[3] = 0                                                # lflag: raw
        a[4] = a[5] = _baud(rate)                               # ispeed/ospeed
        termios.tcsetattr(fd, termios.TCSANOW, a)
    except termios.error as exc:
        os.close(fd)
        raise SerialError(f"{dev} 설정 실패: {exc}") from None
    return fd


def _read_for(fd: int, seconds: float, limit: int) -> bytes:
    buf = bytearray()
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and len(buf) < limit:
        try:
            chunk = os.read(fd, 256)
        except BlockingIOError:
            chunk = b""
        except OSError:
            break
        if chunk:
            buf += chunk
        else:
            time.sleep(0.03)
    return bytes(buf)


def _decode(data: bytes) -> str:
    return data.decode("utf-8", "replace")


def _printable_score(data: bytes) -> float:
    """Fraction of bytes that are ordinary text — low means wrong baud (garbage)."""
    if not data:
        return 0.0
    ok = sum(1 for b in data if b in (9, 10, 13) or 32 <= b <= 126)
    return ok / len(data)


def capture(dev: str, rate: int = 115200, seconds: int = 8, limit: int = 65536) -> str:
    """Passively read the console for `seconds`. Returns decoded text."""
    fd = _open(dev, rate, write=False)
    try:
        return _decode(_read_for(fd, max(1, seconds), limit))
    finally:
        os.close(fd)


def detect_baud(dev: str, candidates=None, seconds_each: float = 1.2) -> dict | None:
    """Sweep common baud rates, score each by how much readable text it yields,
    and return {baud, score, sample} for the best — or None if the line is silent.
    A silent line can be nudged with send_line(dev, baud, "") to elicit a prompt."""
    best = None
    for rate in candidates or COMMON_BAUDS:
        try:
            fd = _open(dev, rate, write=False)
        except SerialError:
            continue
        try:
            data = _read_for(fd, seconds_each, 4096)
        finally:
            os.close(fd)
        if not data:
            continue
        weight = len(data) * _printable_score(data)
        if best is None or weight > best[0]:
            best = (weight, rate, data)
    if best is None:
        return None
    return {"baud": best[1], "score": round(_printable_score(best[2]), 2),
            "sample": _decode(best[2])}


def send_line(dev: str, rate: int, line: str, wait: float = 1.5) -> str:
    """Send one line (CRLF-terminated) and read the reply for `wait` seconds.
    Authorized targets only; the caller logs it."""
    fd = _open(dev, rate, write=True)
    try:
        os.write(fd, (line + "\r\n").encode("utf-8", "replace"))
        return _decode(_read_for(fd, wait, 16384))
    finally:
        os.close(fd)
