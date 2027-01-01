"""Live NFC/RFID read for the PC and Pi builds: tap a tag on a reader.

Universal across both common frequencies. 13.56 MHz (HF) runs through libnfc's
command-line tools (``nfc-poll`` / ``nfc-list``) on a USB reader (PN532, ACR122U,
…); 125 kHz (LF, old EM4100 / HID Prox fobs) runs through an RDM6300-style serial
module read with termios. ``read_any`` tries whichever readers are attached, so
there is nothing to configure — plug in one or both. No Python dependency beyond
the stdlib: just ``libnfc-bin`` for HF, and a serial 125 kHz module for LF.

Phones cannot use this: Android locks the built-in NFC behind its own app-only
framework, and libnfc only speaks to USB/UART readers, not the phone's chip.
"""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field


class NfcError(Exception):
    """No libnfc tool, no reader, or the read failed."""


@dataclass
class Tag:
    uid: str
    kind: str
    detail: list = field(default_factory=list)


# SAK (SEL_RES) byte → a friendly guess at the card family.
_SAK = {0x00: "MIFARE Ultralight / NTAG", 0x08: "MIFARE Classic 1K",
        0x09: "MIFARE Mini", 0x18: "MIFARE Classic 4K", 0x19: "MIFARE Classic 2K",
        0x20: "ISO14443-4 (DESFire 등)", 0x28: "스마트카드 (JCOP)", 0x38: "스마트MX"}


def _run(cmd: list[str], timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)


def _parse(text: str) -> Tag | None:
    uid = atqa = sak = None
    kind = ""
    for raw in text.splitlines():
        s = raw.strip()
        if s.endswith("target:"):
            kind = s[:-len("target:")].strip()
        elif "UID" in s:
            m = re.search(r"([0-9a-fA-F]{2}(?:\s+[0-9a-fA-F]{2})+)", s)
            if m and uid is None:
                uid = m.group(1)
        elif s.startswith("ATQA"):
            m = re.search(r"([0-9a-fA-F]{2}\s+[0-9a-fA-F]{2})", s)
            if m:
                atqa = m.group(1)
        elif s.startswith("SAK"):
            m = re.search(r"([0-9a-fA-F]{2})\s*$", s)
            if m:
                sak = m.group(1)
    if not uid:
        return None
    octets = uid.split()
    guess = _SAK.get(int(sak, 16), f"SAK 0x{sak}") if sak else ""
    detail = []
    if guess:
        detail.append(f"종류: {guess}")
    if atqa:
        detail.append(f"ATQA: {atqa.upper()}")
    if sak:
        detail.append(f"SAK: {sak.upper()}")
    detail.append(f"{len(octets)}바이트 UID")
    kind = (kind or "NFC 태그") + (f" · {guess}" if guess else "")
    return Tag(":".join(b.upper() for b in octets), kind, detail)


def _tool(*names: str) -> str | None:
    for n in names:
        found = shutil.which(n)
        if found:
            return found
    return None


def recover_and_dump(path: str, timeout: int = 180) -> tuple[int, int]:
    """MIFARE Classic: recover the sector keys with mfoc and dump every block to
    `path` (a .mfd file). Returns (recovered_sectors, total_sectors).

    Authorized use only — recovering another card's keys is an attack on the
    card, so the device logs it. Works on MIFARE Classic (broken CRYPTO1); a
    DESFire/AES card will simply yield no keys and raise NfcError.
    """
    mfoc = _tool("mfoc")
    if not mfoc:
        raise NfcError("mfoc가 없습니다. 'apt install mfoc' (PC·파이) 후 다시 시도하세요.")
    try:
        done = _run([mfoc, "-O", path], timeout=timeout)
    except subprocess.TimeoutExpired:
        raise NfcError("키 복구 시간 초과 — 카드를 리더에 붙인 채로 다시 시도하세요.") from None
    except OSError as exc:
        raise NfcError(str(exc)) from None
    text = f"{done.stdout}\n{done.stderr}"
    low = text.lower()
    if "no nfc device" in low or "unable to open" in low:
        raise NfcError("NFC 리더를 찾지 못했습니다. PN532/ACR122U USB 리더를 연결하세요.")
    if "no mifare classic" in low or "not a mifare" in low:
        raise NfcError("MIFARE Classic 카드가 아닙니다 (DESFire/AES 등은 키 복구 불가).")
    total = len(re.findall(r"(?mi)^\s*Sector\s+\d+", text)) or 16
    found = len(re.findall(r"(?i)found\s+key", text))
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        raise NfcError("키를 복구하지 못했습니다 — 기본키가 아닌 카드이거나 읽기가 불안정했습니다.")
    return found, total


def write_clone(path: str, timeout: int = 90) -> None:
    """Write a dump (`path`, a .mfd) onto a 'magic' gen1a card whose UID block is
    writable, with nfc-mfclassic. Raises NfcError on failure.

    Needs a magic/UID-changeable card — a normal card's block 0 (the UID) is
    read-only. Authorized use only; the device logs the write.
    """
    exe = _tool("nfc-mfclassic")
    if not exe:
        raise NfcError("nfc-mfclassic이 없습니다. 'apt install libnfc-bin' 후 다시 시도하세요.")
    if not os.path.exists(path):
        raise NfcError(f"덤프 파일이 없습니다: {path}")
    # W = write card (incl. block 0), a = key A, u = unlocked/magic card.
    try:
        done = _run([exe, "W", "a", "u", path, path], timeout=timeout)
    except subprocess.TimeoutExpired:
        raise NfcError("쓰기 시간 초과 — 매직카드를 리더에 붙인 채로 다시 시도하세요.") from None
    except OSError as exc:
        raise NfcError(str(exc)) from None
    text = f"{done.stdout}\n{done.stderr}"
    low = text.lower()
    if done.returncode == 0 and ("written" in low or "done" in low):
        return
    if "no nfc device" in low or "unable to open" in low:
        raise NfcError("NFC 리더를 찾지 못했습니다.")
    if "unlock" in low or "magic" in low or "block 0" in low:
        raise NfcError("매직카드(UID 변경형 gen1a)가 아닌 것 같습니다 — 복제용 매직카드를 쓰세요.")
    raise NfcError("쓰기 실패 — 매직카드 여부와 카드 접촉을 확인하세요.")


def read_tag(timeout: int = 20) -> Tag | None:
    """Wait up to `timeout` seconds for a tag on the reader. Returns None if the
    reader is there but no tag was tapped; raises NfcError if there is no reader."""
    exe = shutil.which("nfc-poll") or shutil.which("nfc-list")
    if not exe:
        raise NfcError("libnfc 도구(nfc-list)가 없습니다. PC·파이에서 'apt install libnfc-bin' 후 "
                       "USB 리더를 연결하세요.")
    deadline = time.monotonic() + max(2, timeout)
    while time.monotonic() < deadline:
        try:
            done = _run([exe], timeout=10)
        except subprocess.TimeoutExpired:
            continue
        except OSError as exc:
            raise NfcError(str(exc)) from None
        text = f"{done.stdout}\n{done.stderr}"
        low = text.lower()
        if "unable to open" in low or "no nfc device" in low or "nfc_open" in low:
            raise NfcError("NFC 리더를 찾지 못했습니다. PN532/ACR122U USB 리더를 연결하세요.")
        tag = _parse(text)
        if tag:
            return tag
        time.sleep(0.3)
    return None


# --------------------------------------------------------------------------
# 125 kHz (LF) reader — EM4100 via an RDM6300-style UART module.
#
# 13.56 MHz (PN532) and 125 kHz are different radios, so a low-frequency card
# (old EM4100 / HID Prox fobs) needs its own reader. RDM6300 streams the tag ID
# over a 9600-baud serial line; we read it with termios only (no pyserial), so
# the stdlib-only rule still holds. This is read/identify only — writing a 125
# kHz card needs a T5577-capable writer, which is a separate module.
# Pin the device with FLIPFLOP_LF_DEV if auto-detection picks the wrong port.
# --------------------------------------------------------------------------
def _lf_candidates() -> list[str]:
    found = glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*")
    found += ["/dev/serial0", "/dev/ttyAMA0", "/dev/ttyS0"]
    return [d for d in sorted(set(found)) if os.path.exists(d)]


def lf_device() -> str | None:
    """The serial port of a 125 kHz reader, or None if none is attached."""
    env = os.environ.get("FLIPFLOP_LF_DEV")
    if env:
        return env if os.path.exists(env) else None
    cands = _lf_candidates()
    return cands[0] if cands else None


def _parse_lf(buf: bytearray) -> Tag | None:
    """Pull one EM4100 frame out of `buf`: 0x02 + 10 hex (5 data bytes) +
    2 hex XOR checksum + 0x03. Consumes what it reads; returns None for none."""
    while True:
        i = buf.find(2)                              # STX
        if i < 0:
            del buf[:max(0, len(buf) - 1)]           # keep at most a stray byte
            return None
        if len(buf) < i + 14:
            del buf[:i]                              # drop leading garbage, keep partial
            return None
        frame = bytes(buf[i:i + 14])
        del buf[:i + 1]                              # consume through this STX
        if frame[13] != 3:                           # ETX misaligned -> resync
            continue
        try:
            data = bytes.fromhex(frame[1:11].decode("ascii"))
            checksum = int(frame[11:13].decode("ascii"), 16)
        except (ValueError, UnicodeDecodeError):
            continue
        x = 0
        for b in data:
            x ^= b
        if x != checksum:
            continue
        uid = ":".join(f"{b:02X}" for b in data)
        return Tag(uid, "EM4100 (125kHz LF)",
                   ["주파수: 125kHz (LF)", "읽기 전용 — 복제엔 T5577 라이터 필요"])


def read_lf(timeout: int = 8) -> Tag | None:
    """Wait up to `timeout` s for a 125 kHz tag. None if the reader is there but
    no tag was presented; NfcError if there is no 125 kHz reader."""
    import termios
    dev = lf_device()
    if not dev:
        raise NfcError("125kHz 리더가 없습니다 (RDM6300 등 연결, 또는 FLIPFLOP_LF_DEV 지정).")
    try:
        fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOCTTY", 0))
    except OSError as exc:
        raise NfcError(f"125kHz 리더를 열 수 없습니다: {exc}") from None
    try:
        try:
            a = termios.tcgetattr(fd)
            a[0] = termios.IGNPAR                                  # iflag
            a[1] = 0                                               # oflag
            a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL    # cflag
            a[3] = 0                                               # lflag
            a[4] = termios.B9600                                   # ispeed
            a[5] = termios.B9600                                   # ospeed
            termios.tcsetattr(fd, termios.TCSANOW, a)
        except termios.error as exc:
            raise NfcError(f"125kHz 포트 설정 실패: {exc}") from None
        buf = bytearray()
        deadline = time.monotonic() + max(2, timeout)
        while time.monotonic() < deadline:
            try:
                chunk = os.read(fd, 64)
            except BlockingIOError:
                chunk = b""
            except OSError as exc:
                raise NfcError(str(exc)) from None
            if chunk:
                buf += chunk
                tag = _parse_lf(buf)
                if tag:
                    return tag
            else:
                time.sleep(0.05)
        return None
    finally:
        os.close(fd)


def readers() -> list[str]:
    """Which frequencies have a reader attached: 'HF' (13.56), 'LF' (125k)."""
    present = []
    if _tool("nfc-poll", "nfc-list"):
        present.append("HF")
    if lf_device():
        present.append("LF")
    return present


def read_any(timeout: int = 20) -> Tag | None:
    """Universal read: try every reader present — 13.56 MHz (PN532) first, then
    125 kHz — and return the first tag. None if readers are there but no tag was
    tapped; NfcError only if no reader is attached at all."""
    present = readers()
    if not present:
        raise NfcError("리더가 없습니다 — 13.56MHz(PN532) 또는 125kHz 모듈을 연결하세요.")
    each = max(4, timeout // len(present))
    errors = []
    if "HF" in present:
        try:
            tag = read_tag(timeout=each)
            if tag:
                return tag
        except NfcError as exc:
            errors.append(str(exc))
    if "LF" in present:
        try:
            tag = read_lf(timeout=each)
            if tag:
                return tag
        except NfcError as exc:
            errors.append(str(exc))
    if errors and len(errors) == len(present):       # every reader failed
        raise NfcError(" / ".join(errors))
    return None                                      # readers ok, just no tag
