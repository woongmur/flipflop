"""Shared backend for the operator front ends (web dashboard + terminal TUI).

Both read the same live engagement state — scope, audit chain, findings, and
which hardware is present — and run the same read-only recon actions. Attack
actions (crack, clone, WPS, BadUSB) stay on the handheld device UI, where they
get an interactive confirm; here they are recon/analysis only. Pure stdlib.
"""
from __future__ import annotations

import datetime as dt
import json
import shutil

HW_LABELS = {
    "wifi": "WiFi 어댑터", "nfc_hf": "NFC HF · PN532", "nfc_lf": "NFC LF · 125kHz",
    "subghz": "Sub-GHz · SDR", "ble": "BLE", "ir": "IR",
    "can": "CAN/OBD", "badusb": "BadUSB · HID", "serial": "Serial · UART",
}


def _which(*names: str) -> bool:
    return any(shutil.which(n) for n in names)


def _safe(fn) -> bool:
    try:
        return bool(fn())
    except Exception:
        return False


def hardware_status() -> dict:
    """Which capability hardware/tooling is present right now (best effort)."""
    from . import subghz, ble, ir, can, badusb, nfc, serialcon
    try:
        lf = nfc.lf_device() is not None
    except Exception:
        lf = False
    return {
        "wifi": _which("iw", "nmcli", "hcxdumptool"),
        "nfc_hf": _which("nfc-list", "nfc-poll"),
        "nfc_lf": lf,
        "subghz": _safe(subghz.available),
        "ble": _safe(ble.available),
        "ir": _safe(ir.available),
        "can": _safe(can.available) and _safe(can.interfaces),
        "badusb": _safe(badusb.available),
        "serial": _safe(serialcon.available),
    }


def scope_info(eng) -> dict:
    s = eng.scope
    today = dt.date.today()
    inwin = bool(s.start and s.end and s.start <= today <= s.end)
    free = not (getattr(s, "networks", None) or getattr(s, "hosts", None))
    return {"name": s.name or "—", "auth": getattr(s, "authorization", "") or "",
            "start": str(s.start) if s.start else None,
            "end": str(s.end) if s.end else None,
            "in_window": inwin, "free": free}


def audit_tail(eng, n: int = 14) -> list:
    p = eng.root / "audit.jsonl"
    out = []
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines()[-n:]:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            out.append({"t": (e.get("time") or "")[11:19],
                        "event": e.get("event", ""), "data": e.get("data", {})})
    return out


def _audit_count(eng) -> int:
    p = eng.root / "audit.jsonl"
    return len(p.read_text(encoding="utf-8").splitlines()) if p.exists() else 0


def findings(eng) -> list:
    return [{"severity": f.severity, "title": f.title, "detail": getattr(f, "detail", "")}
            for f in eng.findings()]


def snapshot(eng) -> dict:
    """Everything the dashboard/TUI header needs, in one JSON-able dict."""
    hw = hardware_status()
    fnd = findings(eng)
    return {"scope": scope_info(eng), "hardware": hw, "hardware_labels": HW_LABELS,
            "findings": fnd, "audit": audit_tail(eng),
            "counts": {"findings": len(fnd),
                       "hardware": sum(1 for v in hw.values() if v),
                       "audit": _audit_count(eng)}}


# --------------------------------------------------------------------------
# Read-only recon actions, shared by both front ends. Each returns a table
# ({title, cols, rows}) or raises the module's error (graceful "no hardware").
# --------------------------------------------------------------------------
def _log(eng, event, **data):
    if eng is not None:
        try:
            eng.audit.write(event, **data)
        except OSError:
            pass


def act_wifi_scan(eng=None) -> dict:
    from . import wifi
    aps = wifi.scan()
    rows = [{"essid": a.ssid or "(숨김)", "bssid": a.bssid, "ch": a.channel,
             "signal": a.signal, "sec": a.security} for a in aps]
    _log(eng, "wifi_scan", count=str(len(rows)))
    return {"title": "WiFi 스캔", "cols": ["essid", "bssid", "ch", "signal", "sec"], "rows": rows}


def act_ble_scan(eng=None) -> dict:
    from . import ble
    devs = ble.scan(seconds=8)
    rows = [{"name": d.name or "(이름없음)", "mac": d.mac} for d in devs]
    _log(eng, "ble_scan", count=str(len(rows)))
    return {"title": "BLE 스캔", "cols": ["name", "mac"], "rows": rows}


def act_subghz_scan(eng=None, freq: str = "433.92M") -> dict:
    from . import subghz
    evs = subghz.scan(freq=freq, seconds=12)
    rows = [{"device": name, "count": str(count)} for name, count in subghz.summarize(evs)]
    _log(eng, "subghz_scan", freq=freq, count=str(len(rows)))
    return {"title": f"Sub-GHz {freq}", "cols": ["device", "count"], "rows": rows}


def act_nfc_read(eng=None) -> dict:
    from . import nfc
    tag = nfc.read_any(timeout=12)
    if tag is None:
        return {"title": "NFC 읽기", "cols": ["field", "value"],
                "rows": [{"field": "결과", "value": "태그를 찾지 못했습니다"}]}
    _log(eng, "nfc_read", uid=tag.uid)
    return {"title": "NFC 읽기", "cols": ["field", "value"],
            "rows": [{"field": "UID", "value": tag.uid}, {"field": "종류", "value": tag.kind}]}


def act_serial_scan(eng=None) -> dict:
    from . import serialcon
    rows = []
    for p in serialcon.ports():
        try:
            res = serialcon.detect_baud(p, seconds_each=0.8)
        except serialcon.SerialError:
            res = None
        line = res["sample"].strip().splitlines() if res and res.get("sample") else []
        rows.append({"port": p, "baud": str(res["baud"]) if res else "—",
                     "sample": (line[0][:36] if line else "")})
    _log(eng, "serial_scan", count=str(len(rows)))
    return {"title": "Serial 포트", "cols": ["port", "baud", "sample"], "rows": rows}


def act_update_check(eng=None) -> dict:
    from . import update
    try:
        st = update.check()
    except update.UpdateError as exc:
        return {"title": "업데이트", "cols": ["상태"], "rows": [{"상태": f"확인 실패: {exc}"}]}
    _log(eng, "update_check", version=st["version"], latest=st["latest"], update=str(st["update"]))
    state = "업데이트 있음" if st["update"] else "최신"
    return {"title": "업데이트", "cols": ["상태", "현재", "배포", "최신"],
            "rows": [{"상태": state, "현재": st["version"],
                      "배포": st["deployed"][:8] or "—", "최신": st["latest"][:8]}]}


def act_update_apply(eng=None) -> dict:
    from . import update
    try:
        res = update.apply()
    except update.UpdateError as exc:
        return {"title": "업데이트", "cols": ["상태"], "rows": [{"상태": f"실패: {exc}"}]}
    _log(eng, "update_apply", to=res["to"], version=res["version"])
    return {"title": "업데이트", "cols": ["상태", "버전", "커밋"],
            "rows": [{"상태": "완료 (콘솔 다시 열면 반영)", "버전": res["version"], "커밋": res["to"][:8]}]}


ACTIONS = {"wifi_scan": act_wifi_scan, "ble_scan": act_ble_scan,
           "subghz_scan": act_subghz_scan, "nfc_read": act_nfc_read,
           "serial_scan": act_serial_scan,
           "update_check": act_update_check, "update_apply": act_update_apply}
