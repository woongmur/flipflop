"""Nearby Bluetooth / BLE device scan (read-only recon), for the PC and Pi builds.

Uses bluetoothctl (BlueZ) for passive discovery: it lists devices that are
advertising, without pairing, connecting or probing them — safe, like the Wi-Fi
scan. No Python dependency beyond the stdlib.
"""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass


class BleError(Exception):
    """No bluetoothctl, no controller, or the scan failed."""


@dataclass
class Device:
    mac: str
    name: str = ""


def available() -> bool:
    return shutil.which("bluetoothctl") is not None


def _parse_devices(text: str) -> list[Device]:
    """Parse 'Device AA:BB:CC:DD:EE:FF Name…' lines from bluetoothctl."""
    out: list[Device] = []
    for line in text.splitlines():
        p = line.split()
        if len(p) >= 2 and p[0] == "Device":
            out.append(Device(p[1], " ".join(p[2:])))
    return out


def scan(seconds: int = 8) -> list[Device]:
    """Discover advertising devices for `seconds`. Read-only; caller logs it."""
    exe = shutil.which("bluetoothctl")
    if not exe:
        raise BleError("bluetoothctl이 없습니다 (apt install bluez).")
    try:
        subprocess.run([exe, "--timeout", str(seconds), "scan", "on"],
                       capture_output=True, text=True, timeout=seconds + 15)
        done = subprocess.run([exe, "devices"], capture_output=True, text=True, timeout=15)
    except subprocess.TimeoutExpired:
        raise BleError("스캔 시간 초과") from None
    except OSError as exc:
        raise BleError(str(exc)) from None
    low = (done.stderr or "").lower()
    if "no default controller" in low or "not available" in low:
        raise BleError("블루투스 컨트롤러가 없습니다 (어댑터·전원 확인).")
    devs = _parse_devices(done.stdout or "")
    return sorted(devs, key=lambda d: (d.name == "", d.name.lower()))
