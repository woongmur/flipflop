"""Live Wi-Fi scan of nearby access points, for the PC and Pi builds.

Uses the device's own Wi-Fi: NetworkManager (``nmcli``) when present, otherwise
``iw``. A plain scan of nearby APs needs no extra hardware; monitor-mode capture
(handshakes) needs a monitor-capable adapter and is not done here.

Phones cannot use this through Termux: Android keeps Wi-Fi scan results behind
its own framework, out of reach of the Linux user space FLIPFLOP runs in.
"""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from typing import Callable


class WifiError(Exception):
    """Cannot scan: no tool, no Wi-Fi device, or the scan itself failed."""


@dataclass
class AP:
    ssid: str
    bssid: str
    channel: str
    signal: str
    security: str


def _run(cmd: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)


def scan(progress: Callable[[int], None] = lambda n: None) -> list[AP]:
    """Return nearby access points, strongest signal first."""
    if shutil.which("nmcli"):
        return _scan_nmcli(progress)
    if shutil.which("iw"):
        return _scan_iw(progress)
    raise WifiError("nmcli·iw가 없습니다. 네트워크 도구를 설치하세요(PC·파이).")


def _pct(signal: str) -> int:
    try:
        return int(signal.rstrip("%"))
    except ValueError:
        return -1


def _split_terse(line: str) -> list[str]:
    """Split one nmcli --terse line on unescaped ':' (BSSID octets are '\\:')."""
    parts: list[str] = []
    cur: list[str] = []
    i = 0
    while i < len(line):
        c = line[i]
        if c == "\\" and i + 1 < len(line):
            cur.append(line[i + 1])
            i += 2
            continue
        if c == ":":
            parts.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(c)
        i += 1
    parts.append("".join(cur))
    return parts


def _scan_nmcli(progress: Callable[[int], None]) -> list[AP]:
    try:
        done = _run(["nmcli", "-t", "-f", "SSID,BSSID,CHAN,SIGNAL,SECURITY",
                     "dev", "wifi", "list", "--rescan", "yes"])
    except subprocess.TimeoutExpired:
        raise WifiError("스캔이 시간 초과됐습니다") from None
    except OSError as exc:
        raise WifiError(str(exc)) from None
    if done.returncode != 0:
        raise WifiError(done.stderr.strip() or "nmcli 스캔 실패")
    aps: dict[str, AP] = {}
    for line in done.stdout.splitlines():
        parts = _split_terse(line)
        if len(parts) < 5:
            continue
        ssid, bssid, chan, signal, sec = parts[0], parts[1], parts[2], parts[3], parts[4]
        aps[bssid or ssid] = AP(ssid, bssid, chan or "?",
                                f"{signal}%" if signal else "?", sec or "열림")
    out = sorted(aps.values(), key=lambda a: _pct(a.signal), reverse=True)
    progress(len(out))
    return out


def _iw_iface() -> str | None:
    try:
        done = _run(["iw", "dev"])
    except OSError:
        return None
    for line in done.stdout.splitlines():
        line = line.strip()
        if line.startswith("Interface "):
            return line.split()[1]
    return None


def _scan_iw(progress: Callable[[int], None]) -> list[AP]:
    iface = _iw_iface()
    if not iface:
        raise WifiError("와이파이 인터페이스를 찾지 못했습니다")
    try:
        done = _run(["iw", "dev", iface, "scan"])
    except subprocess.TimeoutExpired:
        raise WifiError("스캔이 시간 초과됐습니다") from None
    except OSError as exc:
        raise WifiError(str(exc)) from None
    if done.returncode != 0:
        raise WifiError((done.stderr.strip() or "iw 스캔 실패") + " (루트 권한이 필요할 수 있습니다)")
    aps: list[AP] = []
    cur: AP | None = None
    for raw in done.stdout.splitlines():
        line = raw.strip()
        if line.startswith("BSS "):
            if cur:
                aps.append(cur)
            cur = AP("", line[4:].split("(")[0].strip(), "?", "?", "열림")
        elif cur is None:
            continue
        elif line.startswith("SSID:"):
            cur.ssid = line[5:].strip()
        elif line.startswith("signal:"):
            cur.signal = line.split(":", 1)[1].strip()
        elif line.startswith("DS Parameter set: channel"):
            cur.channel = line.rsplit("channel", 1)[1].strip()
        elif "RSN:" in line:
            cur.security = "WPA2/3"
        elif "WPA:" in line and cur.security == "열림":
            cur.security = "WPA"
    if cur:
        aps.append(cur)
    progress(len(aps))
    return aps


_OPEN = {"", "--", "none", "open", "열림", "열린"}


def _is_open(ap: "AP") -> bool:
    sec = (ap.security or "").strip().lower()
    return sec in _OPEN or "오픈" in sec


def audit_aps(aps: list["AP"]) -> list[tuple[str, str, str]]:
    """Inspect scanned access points for signs worth a defensive look — the
    "check this place" idea: rogue open hotspots, weak crypto, evil-twin clones,
    hidden SSIDs. Returns (severity, title, detail), most serious first.

    This reads only what a normal scan already reveals; it neither connects nor
    attacks. Findings are prompts to look closer, not proof of an attack.
    """
    findings: list[tuple[str, str, str]] = []
    by_ssid: dict[str, list[AP]] = {}
    for ap in aps:
        if ap.ssid:
            by_ssid.setdefault(ap.ssid, []).append(ap)

    for ssid, group in by_ssid.items():
        opens = [a for a in group if _is_open(a)]
        secured = [a for a in group if not _is_open(a)]
        if opens and secured:
            findings.append(("high", f"이블 트윈 의심: {ssid}",
                             "같은 이름의 AP가 하나는 암호 없이 열려 있습니다. "
                             "정상 AP를 흉내 낸 가짜(피싱)일 수 있으니 연결하지 마세요."))

    for ap in aps:
        name = ap.ssid or "(숨김 SSID)"
        sec = (ap.security or "").upper()
        if not ap.ssid:
            findings.append(("info", f"숨김 SSID · ch{ap.channel}",
                             f"이름을 숨긴 AP (BSSID {ap.bssid or '불명'}). 그 자체로 위협은 아닙니다."))
        elif _is_open(ap):
            findings.append(("low", f"암호 없는 AP: {name}",
                             "열린 네트워크 — 붙으면 트래픽이 평문으로 노출됩니다. "
                             "공용 핫스팟을 가장한 함정일 수 있습니다."))
        elif "WEP" in sec:
            findings.append(("medium", f"취약한 WEP: {name}",
                             "WEP 암호는 수 분 내 깨집니다. 안전하지 않습니다."))
        elif "WPA" in sec and "WPA2" not in sec and "WPA3" not in sec:
            findings.append(("low", f"구형 WPA: {name}", f"보안 {ap.security}. 최신 기기는 WPA2/3을 쓰세요."))

    order = {"high": 0, "medium": 1, "low": 2, "info": 3}
    findings.sort(key=lambda f: order.get(f[0], 9))
    return findings
