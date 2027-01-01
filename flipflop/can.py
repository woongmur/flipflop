"""Authorized automotive testing over the CAN bus (SocketCAN) — for Autobahn jobs.

Reads and writes CAN frames through the Linux kernel's raw CAN sockets, using the
stdlib ``socket`` module only (no python-can to install). Sniffing the bus is
read-only recon; OBD-II reads are standard diagnostics; sending a frame is an
active test, so the caller scope-gates, confirms and logs it. Bringing a hardware
interface up needs root and is done with ``ip``. Works with an MCP2515 (SPI) or a
USB-CAN / slcan adapter wired to the vehicle's OBD-II CAN pins (6 = CAN-H, 14 = CAN-L).

NEVER flood or fuzz a bus on a vehicle that can move — bench / authorized only.
"""
from __future__ import annotations

import os
import socket
import struct
import subprocess
import time
from dataclasses import dataclass

CAN_FRAME = struct.Struct("=IB3x8s")     # can_id, can_dlc, 3 pad, data[8] — SocketCAN
EFF_FLAG = 0x80000000                     # extended (29-bit) identifier flag
OBD_REQ = 0x7DF                           # OBD-II functional request id
OBD_RESP_LO, OBD_RESP_HI = 0x7E8, 0x7EF   # ECU response id range


class CanError(Exception):
    """No CAN support, no interface up, or the operation failed."""


@dataclass
class Frame:
    can_id: int
    data: bytes
    ext: bool = False

    def id_hex(self) -> str:
        return f"{self.can_id:08X}" if self.ext else f"{self.can_id:03X}"


def available() -> bool:
    """True where the kernel offers raw CAN sockets (Linux)."""
    return hasattr(socket, "AF_CAN") and hasattr(socket, "CAN_RAW")


def interfaces() -> list[str]:
    """CAN interfaces the kernel knows (can0, vcan0, slcan0 …), any state."""
    out, root = [], "/sys/class/net"
    try:
        names = os.listdir(root)
    except OSError:
        return out
    for n in sorted(names):
        try:
            with open(f"{root}/{n}/type") as fh:
                if fh.read().strip() == "280":        # ARPHRD_CAN
                    out.append(n)
        except OSError:
            continue
    return out


def is_up(iface: str) -> bool:
    try:
        with open(f"/sys/class/net/{iface}/operstate") as fh:
            return fh.read().strip() != "down"
    except OSError:
        return False


def bring_up(iface: str = "can0", bitrate: int = 500000) -> None:
    """Configure and raise a CAN interface (needs root). 500 kbit/s is the most
    common car bus rate; 250 k for some trucks/older ECUs."""
    steps = (["ip", "link", "set", iface, "type", "can", "bitrate", str(bitrate)],
             ["ip", "link", "set", iface, "up"])
    for cmd in steps:
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError) as exc:
            raise CanError(str(exc)) from None
        if done.returncode != 0:
            low = (done.stderr or "").lower()
            if "not permitted" in low or "permission" in low:
                raise CanError(f"{iface} 설정엔 루트 권한이 필요합니다 (sudo).")
            if "busy" in low:                          # already configured/up — fine
                continue
            raise CanError(f"{iface} 올리기 실패: {done.stderr.strip() or done.returncode}")


def _open(iface: str):
    if not available():
        raise CanError("이 시스템은 SocketCAN을 지원하지 않습니다 (리눅스 전용).")
    try:
        s = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
        s.bind((iface,))
    except OSError as exc:
        raise CanError(f"{iface} 열기 실패: {exc} — 인터페이스가 up 인지 확인하세요.") from None
    return s


def _parse(frame: bytes) -> Frame:
    can_id, dlc, data = CAN_FRAME.unpack(frame)
    ext = bool(can_id & EFF_FLAG)
    can_id &= 0x1FFFFFFF if ext else 0x7FF
    return Frame(can_id, data[:min(dlc, 8)], ext)


def sniff(iface: str, seconds: float = 5.0, limit: int = 2000) -> list[Frame]:
    """Passively capture frames for `seconds` (read-only recon)."""
    s = _open(iface)
    s.settimeout(0.3)
    frames, deadline = [], time.monotonic() + seconds
    try:
        while time.monotonic() < deadline and len(frames) < limit:
            try:
                raw = s.recv(16)
            except socket.timeout:
                continue
            except OSError as exc:
                raise CanError(str(exc)) from None
            if len(raw) >= CAN_FRAME.size:
                frames.append(_parse(raw[:CAN_FRAME.size]))
    finally:
        s.close()
    return frames


def summarize(frames: list[Frame]) -> list[tuple[str, int]]:
    """Distinct arbitration IDs seen, most frequent first."""
    counts: dict[str, int] = {}
    for f in frames:
        counts[f.id_hex()] = counts.get(f.id_hex(), 0) + 1
    return sorted(counts.items(), key=lambda kv: kv[1], reverse=True)


def send(iface: str, can_id: int, data: bytes, ext: bool = False) -> None:
    """Transmit ONE frame. Active test — the caller must be authorized and log it.
    Never use this to flood or fuzz a bus on a vehicle that can move."""
    if len(data) > 8:
        raise CanError("CAN 데이터는 최대 8바이트입니다.")
    cid = (can_id & (0x1FFFFFFF if ext else 0x7FF)) | (EFF_FLAG if ext else 0)
    s = _open(iface)
    try:
        s.send(CAN_FRAME.pack(cid, len(data), bytes(data).ljust(8, b"\x00")))
    except OSError as exc:
        raise CanError(str(exc)) from None
    finally:
        s.close()


def parse_frame(text: str) -> tuple[int, bytes, bool]:
    """Parse candump/cansend syntax 'ID#DATA' (hex), e.g. '7DF#0201050000000000'."""
    if "#" not in text:
        raise CanError("형식: ID#DATA  (예: 7DF#0201050000000000)")
    sid, hexd = text.split("#", 1)
    sid, hexd = sid.strip(), hexd.strip().replace(" ", "")
    try:
        can_id = int(sid, 16)
        data = bytes.fromhex(hexd) if hexd else b""
    except ValueError:
        raise CanError("16진수 형식이 아닙니다 (예: 7DF#0201050000000000).") from None
    if len(data) > 8:
        raise CanError("CAN 데이터는 최대 8바이트입니다.")
    return can_id, data, len(sid) > 3


# ---- OBD-II standard diagnostics (read-only, single-frame mode-01 PIDs) ----
def obd_pid(iface: str, pid: int, timeout: float = 1.0) -> bytes | None:
    """Query one single-frame OBD-II mode-01 PID; return its data bytes or None."""
    s = _open(iface)
    s.settimeout(timeout)
    try:
        s.send(CAN_FRAME.pack(OBD_REQ, 8, bytes([0x02, 0x01, pid, 0, 0, 0, 0, 0])))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                raw = s.recv(16)
            except socket.timeout:
                break
            f = _parse(raw[:CAN_FRAME.size])
            if (OBD_RESP_LO <= f.can_id <= OBD_RESP_HI and len(f.data) >= 3
                    and f.data[1] == 0x41 and f.data[2] == pid):
                n = f.data[0] & 0x0F                    # ISO-TP single-frame length
                return f.data[3:1 + n]
    except OSError as exc:
        raise CanError(str(exc)) from None
    finally:
        s.close()
    return None


def obd_basics(iface: str) -> list[tuple[str, str]]:
    """A few human-readable live values, for ECUs that answer OBD-II."""
    out = []
    spd = obd_pid(iface, 0x0D)
    if spd:
        out.append(("속도", f"{spd[0]} km/h"))
    rpm = obd_pid(iface, 0x0C)
    if rpm and len(rpm) >= 2:
        out.append(("RPM", f"{(rpm[0] * 256 + rpm[1]) // 4}"))
    tmp = obd_pid(iface, 0x05)
    if tmp:
        out.append(("냉각수", f"{tmp[0] - 40} °C"))
    thr = obd_pid(iface, 0x11)
    if thr:
        out.append(("스로틀", f"{thr[0] * 100 // 255} %"))
    return out
