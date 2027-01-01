"""Sub-GHz (315 / 433 / 868 MHz) receive & analyse, for authorized testing.

Listens with an RTL-SDR through ``rtl_433``, which decodes hundreds of remotes,
sensors and TPMS into JSON — so there is nothing to parse by hand and no Python
dependency beyond the stdlib. Receiving and analysing is read-only and safe.

Transmitting or cloning a remote needs a TX-capable radio (CC1101) and is done
ONLY against authorized targets — and NEVER for rolling-code remotes (KeeLoq,
car keys), which FLIPFLOP refuses by design. Capturing the raw signal to study
is fine; replaying a rolling code to operate something is not.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass


class SubGhzError(Exception):
    """No rtl_433, no SDR dongle, or the capture failed."""


@dataclass
class Event:
    model: str
    ident: str
    extra: str = ""


def _tool(*names: str) -> str | None:
    for n in names:
        found = shutil.which(n)
        if found:
            return found
    return None


def available() -> bool:
    """True when rtl_433 (the decoder) is installed."""
    return _tool("rtl_433") is not None


def _parse(text: str) -> list[Event]:
    """Turn rtl_433 JSON lines into events (one per decoded transmission)."""
    events: list[Event] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        model = str(obj.get("model") or obj.get("device") or "unknown")
        ident = str(obj.get("id", obj.get("address", "")))
        bits = [f"{k}={obj[k]}" for k in ("channel", "button", "cmd", "state", "code")
                if k in obj]
        events.append(Event(model, ident, " ".join(bits)))
    return events


def scan(freq: str = "433.92M", seconds: int = 20) -> list[Event]:
    """Listen on `freq` for `seconds` and return every decoded transmission.
    Read-only. Needs an RTL-SDR dongle; the caller logs the capture."""
    exe = _tool("rtl_433")
    if not exe:
        raise SubGhzError("rtl_433이 없습니다 (apt install rtl-433) — RTL-SDR 동글이 필요합니다.")
    cmd = [exe, "-F", "json", "-T", str(seconds), "-f", freq]
    try:
        done = subprocess.run(cmd, capture_output=True, text=True,
                              errors="replace", timeout=seconds + 25)
    except subprocess.TimeoutExpired as exc:               # backup: -T should self-exit
        out = exc.stdout or ""
        return _parse(out if isinstance(out, str) else out.decode("utf-8", "replace"))
    except OSError as exc:
        raise SubGhzError(str(exc)) from None
    low = (done.stderr or "").lower()
    if "no supported devices" in low or "usb_claim" in low or "found 0" in low:
        raise SubGhzError("RTL-SDR 동글을 찾지 못했습니다 (연결·드라이버 확인).")
    return _parse(done.stdout or "")


def summarize(events: list[Event]) -> list[tuple[str, int]]:
    """Distinct devices seen (model + id), most frequent first."""
    counts: dict[str, int] = {}
    for e in events:
        label = e.model + (f" #{e.ident}" if e.ident else "")
        counts[label] = counts.get(label, 0) + 1
    return sorted(counts.items(), key=lambda kv: kv[1], reverse=True)
