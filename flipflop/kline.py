"""K-line diagnostics (KWP2000 / ISO 9141-2) for authorized vehicle testing.

K-line is a single bidirectional wire (~12 V), so a bare USB-TTL cannot drive it:
you need a K-line transceiver (e.g. an L9637D) between the UART and the car's pin.
Because TX and RX share the one wire, every byte you send is echoed back on RX —
this module reads and drops that echo.

Reading ECU identification and stored trouble codes is diagnostics, the same thing
any OBD scan tool does. Use it on vehicles you own or are authorized to test; the
caller logs it. It never touches immobilizer, key or security-access data.

Init timing (the 5-baud slow init and the fast-init wake-up) depends on the
adapter and driver; the message layer is exact. Linux only (custom baud via
serialcon's termios2 path).
"""
from __future__ import annotations

import os
import time

from . import serialcon

BAUD = serialcon.KLINE_BAUD                 # 10400
INIT_ADDR = 0x33                            # ISO 9141 / KWP slow-init address (engine)
TESTER = 0xF1                               # our source address
ECU = 0x10                                  # common functional target

# KWP2000 service IDs (request; positive response = id + 0x40)
START_COMM = 0x81
STOP_COMM = 0x82
TESTER_PRESENT = 0x3E
READ_ECU_ID = 0x1A                          # + identification option byte
READ_DTC = 0x18                             # read diagnostic trouble codes by status
READ_DATA_LOCAL = 0x21                      # read data by local identifier
CLEAR_DTC = 0x14                            # clear diagnostic information (write)
POSITIVE = 0x40
NEG = 0x7F                                   # negative-response marker

SLOW_ADDRS = (0x33, 0x11, 0x10)            # addresses to try during auto-detect


def protocol_name(keybytes) -> str:
    """Name the protocol variant from the init key bytes."""
    if not keybytes:
        return "KWP2000"
    kb1, kb2 = keybytes
    if kb2 == 0x8F:
        return "KWP2000 (ISO 14230)"
    if (kb1, kb2) in ((0x08, 0x08), (0x94, 0x94)):
        return "ISO 9141-2"
    return f"ISO/KWP (KB {kb1:02X}{kb2:02X})"


class KLineError(Exception):
    """No port/transceiver, init failed, or a malformed exchange."""


def available() -> bool:
    return serialcon.available()


def _checksum(data: bytes) -> int:
    return sum(data) & 0xFF


def build_request(data: bytes, target: int = ECU, source: int = TESTER) -> bytes:
    """A KWP2000 message: format byte (address + length), target, source, data, checksum."""
    data = bytes(data)
    n = len(data)
    if n <= 0x3F:
        head = bytes([0x80 | n, target, source])          # length in the format byte
    else:
        head = bytes([0x80, target, source, n])           # length in its own byte
    body = head + data
    return body + bytes([_checksum(body)])


def parse_responses(buf: bytes) -> list[dict]:
    """Best-effort split of a receive buffer into KWP messages. Each dict has
    target, source, data (service id + payload) and ok (checksum matched)."""
    out: list[dict] = []
    i, n = 0, len(buf)
    while i < n:
        fmt = buf[i]
        if fmt & 0xC0 == 0:                                # no address bytes (rare on K-line)
            addr_len = 0
        else:
            addr_len = 2
        if i + 1 + addr_len > n:
            break
        length = fmt & 0x3F
        idx = i + 1
        target = source = None
        if addr_len:
            target, source = buf[idx], buf[idx + 1]
            idx += 2
        if length == 0:                                    # length in a separate byte
            if idx >= n:
                break
            length = buf[idx]
            idx += 1
        end = idx + length
        if end >= n + 1 or end > n:                        # need data + 1 checksum byte
            break
        data = buf[idx:end]
        cs = buf[end] if end < n else None
        frame = buf[i:end]
        out.append({"target": target, "source": source, "data": bytes(data),
                    "ok": cs is not None and cs == _checksum(frame)})
        i = end + 1
    return out


def _read_some(fd: int, count: int, seconds: float) -> bytes:
    buf = bytearray()
    deadline = time.monotonic() + seconds
    while len(buf) < count and time.monotonic() < deadline:
        try:
            chunk = os.read(fd, count - len(buf))
        except BlockingIOError:
            chunk = b""
        except OSError:
            break
        if chunk:
            buf += chunk
        else:
            time.sleep(0.01)
    return bytes(buf)


class Session:
    """An open K-line session. Send requests, then close()."""

    def __init__(self, dev: str, fd: int, keybytes, target: int = ECU,
                 source: int = TESTER, log=None):
        self.dev, self.fd, self.keybytes = dev, fd, keybytes
        self.target, self.source, self.log = target, source, log
        self.address, self.protocol = target, None      # filled in by auto_init

    def request(self, *data: int, wait: float = 1.0) -> list[dict]:
        import termios
        frame = build_request(bytes(data), self.target, self.source)
        os.write(self.fd, frame)
        try:
            termios.tcdrain(self.fd)
        except termios.error:
            pass
        echo = _read_some(self.fd, len(frame), 0.3)         # K-line echoes the TX back
        pre = b"" if echo == frame else echo                # pty (no echo): keep as data
        resp = pre + serialcon._read_for(self.fd, wait, 4096)
        if self.log is not None:
            self.log(frame, resp)
        return parse_responses(resp)

    def close(self) -> None:
        try:
            self.request(STOP_COMM, wait=0.3)
        except Exception:
            pass
        try:
            os.close(self.fd)
        except OSError:
            pass


def slow_init(dev: str, addr: int = INIT_ADDR, log=None) -> Session:
    """ISO 9141-2 / KWP2000 5-baud slow init. Sends the address at 5 baud, then
    reads the 0x55 sync and the two key bytes at 10400."""
    import termios
    fd5 = serialcon._open(dev, 5, write=True)               # custom 5 baud (termios2)
    try:
        os.write(fd5, bytes([addr]))
        try:
            termios.tcdrain(fd5)                            # blocks ~2 s on real hardware
        except termios.error:
            pass
    finally:
        os.close(fd5)
    fd = serialcon._open(dev, BAUD, write=True)
    try:
        time.sleep(0.05)
        head = _read_some(fd, 3, 0.6)                       # 0x55, KB1, KB2
        if len(head) < 3 or head[0] != 0x55:
            os.close(fd)
            raise KLineError("슬로우 init 동기(0x55) 실패 — 배선·트랜시버·전원을 확인하세요.")
        kb1, kb2 = head[1], head[2]
        try:                                               # W4, then echo ~KB2; ECU echoes ~addr
            time.sleep(0.03)
            os.write(fd, bytes([(~kb2) & 0xFF]))
            termios.tcdrain(fd)
            _read_some(fd, 1, 0.3)
        except (termios.error, OSError):
            pass
        if log is not None:
            log(bytes([addr]), head)
        return Session(dev, fd, (kb1, kb2), log=log)
    except KLineError:
        raise
    except OSError as exc:
        os.close(fd)
        raise KLineError(f"슬로우 init 실패: {exc}") from None


def fast_init(dev: str, target: int = ECU, source: int = TESTER, log=None) -> Session:
    """KWP2000 fast init: a ~25 ms low / ~25 ms high wake-up, then StartCommunication."""
    import termios
    low = serialcon._open(dev, 360, write=True)             # 0x00 @ ~360 baud ≈ 25 ms low
    try:
        os.write(low, b"\x00")
        try:
            termios.tcdrain(low)
        except termios.error:
            pass
        time.sleep(0.025)                                  # complete the high half of Tinil
    finally:
        os.close(low)
    fd = serialcon._open(dev, BAUD, write=True)
    sess = Session(dev, fd, None, target, source, log)
    resp = sess.request(START_COMM, wait=0.6)
    ok = any(m["data"] and m["data"][0] == START_COMM + POSITIVE for m in resp)
    if not ok:
        os.close(fd)
        raise KLineError("패스트 init StartCommunication 응답 없음 — 트랜시버·배선을 확인하세요.")
    return sess


def auto_init(dev: str, log=None) -> Session:
    """Detect the init and address on connect: try fast init (KWP2000), then slow
    init across the common addresses. Fills in session.protocol and .address."""
    try:
        sess = fast_init(dev, log=log)
        sess.protocol, sess.address = "KWP2000 (fast)", ECU
        return sess
    except KLineError:
        pass
    for addr in SLOW_ADDRS:
        try:
            sess = slow_init(dev, addr=addr, log=log)
            sess.protocol, sess.address = protocol_name(sess.keybytes), addr
            return sess
        except KLineError:
            continue
    raise KLineError("자동 연결 실패 — 트랜시버·배선·점화 ON(IG)을 확인하세요.")


def clear_dtcs(session: "Session", group: int = 0xFF00) -> bool:
    """clearDiagnosticInformation (0x14). Erases stored trouble codes. A write —
    authorized vehicles only; the caller confirms and logs it."""
    resp = session.request(CLEAR_DTC, (group >> 8) & 0xFF, group & 0xFF, wait=1.5)
    return any(m["data"] and m["data"][0] == CLEAR_DTC + POSITIVE for m in resp)


def _decode_dtcs(payload: bytes) -> list[str]:
    """Turn raw DTC bytes into P/C/B/U codes (2 bytes each, ISO 15031-6 encoding)."""
    codes = []
    for i in range(0, len(payload) - 1, 2):
        hi, lo = payload[i], payload[i + 1]
        if hi == 0 and lo == 0:
            continue
        letter = "PCBU"[(hi >> 6) & 0x3]
        codes.append(f"{letter}{(hi >> 4) & 0x3}{hi & 0xF:X}{lo:02X}")
    return codes


def _begin(dev: str, mode: str, log=None) -> "Session":
    if mode == "auto":
        return auto_init(dev, log=log)
    if mode == "fast":
        sess = fast_init(dev, log=log)
        sess.protocol = "KWP2000 (fast)"
        return sess
    sess = slow_init(dev, log=log)
    sess.protocol = protocol_name(sess.keybytes)
    return sess


def scan(dev: str, mode: str = "auto", log=None) -> dict:
    """Init (auto/slow/fast), read ECU identification and stored DTCs, then close.
    Read-only."""
    sess = _begin(dev, mode, log=log)
    try:
        ident = sess.request(READ_ECU_ID, 0x9B)             # ECU identification table
        id_bytes = b"".join(m["data"][1:] for m in ident
                            if m["data"] and m["data"][0] == READ_ECU_ID + POSITIVE)
        ident_txt = "".join(chr(b) if 32 <= b <= 126 else "." for b in id_bytes) or "(없음)"
        dtc = sess.request(READ_DTC, 0x00, 0xFF, 0x00)      # all DTCs by status
        dtc_bytes = b"".join(m["data"][1:] for m in dtc
                            if m["data"] and m["data"][0] == READ_DTC + POSITIVE)
        codes = _decode_dtcs(dtc_bytes)
        return {"mode": mode, "keybytes": sess.keybytes, "protocol": sess.protocol,
                "address": sess.address, "ident": ident_txt[:120], "dtcs": codes}
    finally:
        sess.close()
