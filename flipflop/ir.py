"""Infra-red capture & replay (TV / AC / projector remotes), for the Pi build.

Uses ir-ctl (v4l-utils) on a /dev/lircN device: record a raw IR frame to a file,
replay it later. A cheap IR receiver (capture) + IR LED (replay) is all the
hardware needed. Capture is read-only; replay reproduces a remote you captured —
authorized use, and the device logs it.
"""
from __future__ import annotations

import glob
import os
import shutil
import subprocess
from typing import Optional


class IrError(Exception):
    """No ir-ctl, no /dev/lirc device, or the capture/replay failed."""


def _dev() -> Optional[str]:
    found = sorted(glob.glob("/dev/lirc*"))
    return found[0] if found else None


def available() -> bool:
    return shutil.which("ir-ctl") is not None and _dev() is not None


def record(path: str, seconds: int = 8, dev: Optional[str] = None) -> int:
    """Capture a raw IR frame to `path`. Returns the byte size captured."""
    exe = shutil.which("ir-ctl")
    if not exe:
        raise IrError("ir-ctl이 없습니다 (apt install v4l-utils).")
    dev = dev or _dev()
    if not dev:
        raise IrError("/dev/lirc 장치가 없습니다 (IR 수신 모듈·드라이버 확인).")
    try:
        subprocess.run(["timeout", str(seconds), exe, "-d", dev, "-r", path],
                       capture_output=True, text=True, timeout=seconds + 10)
    except subprocess.TimeoutExpired:
        pass                                      # timeout wrapper is the normal stop
    except OSError as exc:
        raise IrError(str(exc)) from None
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        raise IrError("수신 실패 — 리모콘을 IR 수신부에 겨누고 버튼을 누르세요.")
    return os.path.getsize(path)


def replay(path: str, dev: Optional[str] = None) -> None:
    """Replay a captured raw IR frame. Authorized use; the caller logs it."""
    exe = shutil.which("ir-ctl")
    if not exe:
        raise IrError("ir-ctl이 없습니다 (apt install v4l-utils).")
    if not os.path.exists(path):
        raise IrError(f"IR 파일이 없습니다: {path}")
    dev = dev or _dev()
    if not dev:
        raise IrError("/dev/lirc 송신 장치가 없습니다 (IR LED 확인).")
    try:
        done = subprocess.run([exe, "-d", dev, "-s", path],
                              capture_output=True, text=True, timeout=15)
    except OSError as exc:
        raise IrError(str(exc)) from None
    if done.returncode != 0:
        raise IrError(done.stderr.strip() or "IR 송신 실패")


def saved(capture_dir: str) -> list[str]:
    """Saved .ir capture files in a directory, newest name last."""
    return sorted(glob.glob(os.path.join(capture_dir, "*.ir")))
