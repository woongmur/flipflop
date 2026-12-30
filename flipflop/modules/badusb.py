"""Static review of DuckyScript before it is used in an approved USB test."""
import re

from ..core import Finding, Module

RULES = [
    ("high", "원격 코드 다운로드/실행", r"\biex\b|invoke-expression|downloadstring|(curl|wget)\b.*\|\s*(ba)?sh"),
    ("high", "보안 기능 비활성화", r"set-mppreference|disablerealtimemonitoring|netsh\s+advfirewall.*off"),
    ("medium", "지속성 설정", r"schtasks|currentversion\\run\b|crontab|authorized_keys"),
    ("medium", "창 숨김/정책 우회", r"-w(indowstyle)?\s+h(idden)?\b|executionpolicy\s+bypass|-ep\s+bypass"),
    ("low", "외부 주소 포함", r"https?://"),
]


def run(ctx, path):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    clean = True
    for severity, title, pattern in RULES:
        hits = [str(n) for n, line in enumerate(lines, 1)
                if not line.lstrip().upper().startswith("REM") and re.search(pattern, line, re.I)]
        if hits:
            clean = False
            yield Finding(severity, f"스크립트: {title}", f"{path.name} {', '.join(hits[:20])}번째 줄",
                          "승인된 테스트 항목인지 확인하고 실행 후 원상 복구하세요.")
    if clean:
        yield Finding("info", "스크립트: 알려진 위험 패턴 없음", f"{path.name}, {len(lines)}줄. 수동 검토를 대신하지 않습니다.")


MODULE = Module("badusb", "zero", "BadUSB", "DuckyScript(.txt) 실행 전 위험 동작 검토", run, (".txt",), "usb")
