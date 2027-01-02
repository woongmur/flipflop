"""Terminal operator console (TUI) — the CLI face of FLIPFLOP.

A hacker-styled interactive shell over the same backend as the web dashboard:
a banner, a live scope/hardware header, and recon commands (wifi scan, ble scan,
subghz scan, nfc read) plus scope / audit / findings readouts. Pure stdlib ANSI,
so it runs over SSH or a serial console with nothing installed.
"""
from __future__ import annotations

from . import console

M = "\033[38;2;53;224;194m"   # mint
D = "\033[38;2;95;122;116m"   # dim
A = "\033[38;2;255;180;84m"   # amber
R = "\033[38;2;255;93;93m"    # red
W = "\033[97m"
B = "\033[1m"
X = "\033[0m"

BANNER = M + B + r"""
 ███████ ██      ██ ██████  ███████ ██       ██████  ██████
 ██      ██      ██ ██   ██ ██      ██      ██    ██ ██   ██
 █████   ██      ██ ██████  █████   ██      ██    ██ ██████
 ██      ██      ██ ██      ██      ██      ██    ██ ██
 ██      ███████ ██ ██      ██      ███████  ██████  ██""" + X + D + "  operator" + X

HELP = [
    ("status", "스코프·하드웨어 요약"), ("scope", "승인 범위 상세"),
    ("hw", "연결된 하드웨어"), ("audit", "최근 감사 로그"), ("findings", "발견 사항"),
    ("wifi scan", "주변 AP 스캔"), ("ble scan", "주변 BLE 기기"),
    ("subghz scan [freq]", "Sub-GHz 수신 (기본 433.92M)"), ("nfc read", "NFC 태그 읽기"),
    ("serial scan", "시리얼 포트·보드레이트 탐지"),
    ("update [apply]", "최신 코드 확인 (apply=설치, 리빌드 없이)"),
    ("clear", "화면 지우기"), ("quit", "종료"),
]


def _hw_line(hw, labels) -> str:
    parts = []
    for k, v in hw.items():
        col = M if v else D
        parts.append(f"{col}{'●' if v else '○'} {labels[k]}{X}")
    return "  ".join(parts)


def _status(eng) -> None:
    snap = console.snapshot(eng)
    sc = snap["scope"]
    auth = f" · {sc['auth']}" if sc["auth"] else ""
    tag = f"{M}[AUTHORIZED]{X}" if sc["in_window"] else f"{A}[자유 모드]{X}" if sc["free"] else f"{R}[기간 아님]{X}"
    print(f"{D} scope {X}{W}{sc['name']}{X}{D}{auth}{X}   {tag}   "
          f"{D}findings {X}{M}{snap['counts']['findings']}{X}   "
          f"{D}audit {X}{M}{snap['counts']['audit']}{X}")
    print(f" {_hw_line(snap['hardware'], snap['hardware_labels'])}\n")


def _table(res) -> None:
    cols, rows = res["cols"], res["rows"]
    width = {c: max(len(c), *([len(str(r.get(c, ''))) for r in rows] or [0])) for c in cols}
    print(" " + "  ".join(f"{D}{c.upper():<{width[c]}}{X}" for c in cols))
    for r in rows:
        print(" " + "  ".join(f"{M}{str(r.get(c, '')):<{width[c]}}{X}" for c in cols))
    if not rows:
        print(f" {D}(결과 없음){X}")


def _run(eng, name, **kw) -> None:
    print(f"{D} [*] 실행 중…{X}")
    try:
        res = console.ACTIONS[name](eng, **kw)
    except Exception as exc:                       # module errors: no hardware etc.
        print(f"{R} [!] {exc}{X}")
        return
    print(f"{M} [+] {res['title']}{X}")
    _table(res)


def _help() -> None:
    print(f"{D} 명령:{X}")
    for cmd, desc in HELP:
        print(f"  {M}{cmd:<20}{X}{D}{desc}{X}")


def dispatch(eng, line: str) -> bool:
    """Run one command line. Returns False to quit, True to keep going."""
    parts = line.split()
    cmd, rest = parts[0].lower(), parts[1:]
    sub = rest[0].lower() if rest else ""
    if cmd in ("quit", "exit", "q"):
        return False
    if cmd in ("help", "?", "h"):
        _help()
    elif cmd == "clear":
        print("\033[2J\033[H", end="")
    elif cmd == "status":
        _status(eng)
    elif cmd == "scope":
        _scope(eng)
    elif cmd in ("hw", "hardware"):
        snap = console.snapshot(eng)
        print(" " + _hw_line(snap["hardware"], snap["hardware_labels"]))
    elif cmd == "audit":
        for e in console.audit_tail(eng):
            d = " ".join(f"{k}={v}" for k, v in e["data"].items())
            print(f" {D}{e['t']}{X} {M}{e['event']}{X} {D}{d}{X}")
    elif cmd == "findings":
        for f in console.findings(eng):
            print(f" {A}[{f['severity']}]{X} {W}{f['title']}{X} {D}{f['detail']}{X}")
    elif cmd == "wifi" and sub == "scan":
        _run(eng, "wifi_scan")
    elif cmd == "ble" and sub == "scan":
        _run(eng, "ble_scan")
    elif cmd == "nfc" and sub == "read":
        _run(eng, "nfc_read")
    elif cmd == "subghz" and sub == "scan":
        _run(eng, "subghz_scan", freq=rest[1] if len(rest) > 1 else "433.92M")
    elif cmd == "serial" and sub == "scan":
        _run(eng, "serial_scan")
    elif cmd == "update":
        _run(eng, "update_apply" if sub == "apply" else "update_check")
    else:
        print(f"{R} 모르는 명령:{X} {line}   {D}('help'){X}")
    return True


def _scope(eng) -> None:
    sc = console.scope_info(eng)
    print(f" {D}대상  {X}{W}{sc['name']}{X}")
    print(f" {D}승인  {X}{sc['auth'] or '—'}")
    print(f" {D}기간  {X}{sc['start'] or '—'} ~ {sc['end'] or '—'}"
          f"  {(M + '(유효)' + X) if sc['in_window'] else (R + '(범위 밖)' + X)}")
    if sc["free"]:
        print(f" {A} 자유 모드 — networks/hosts 미설정{X}")


def run(eng) -> None:
    print(BANNER + "\n")
    _status(eng)
    print(f"{D} 'help' 명령 목록 · 'quit' 종료{X}\n")
    while True:
        try:
            line = input(f"{M}flipflop{D}:~${X} ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if line and not dispatch(eng, line):
            break
