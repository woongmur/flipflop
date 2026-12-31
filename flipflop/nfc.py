"""Live NFC read for the PC and Pi builds: tap a tag on a USB reader.

Drives a USB NFC reader (PN532, ACR122U, …) through libnfc's command-line tools
(``nfc-poll`` / ``nfc-list``), so there is no Python dependency to install — just
``libnfc-bin`` and a reader. Returns the tag's UID and a best-effort type guess.

Phones cannot use this: Android locks the built-in NFC behind its own app-only
framework, and libnfc only speaks to USB/UART readers, not the phone's chip.
"""
from __future__ import annotations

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
