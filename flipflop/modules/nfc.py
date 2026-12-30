"""Offline review of Flipper Zero .nfc dumps: is this access card cloneable?"""
from ..core import Finding, Module
from ..flipperfile import fields

DEFAULT_KEYS = {"FFFFFFFFFFFF", "A0A1A2A3A4A5", "D3F7D3F7D3F7", "000000000000"}


def _trailers(data):
    for key, value in data.items():
        name, _, number = key.partition(" ")
        if name != "Block" or not number.isdigit():
            continue
        n = int(number)
        raw = value.replace(" ", "").upper()
        if (n % 4 == 3 if n < 128 else n % 16 == 15) and len(raw) == 32:
            yield (n // 4 if n < 128 else 32 + (n - 128) // 16), raw[:12], raw[20:]


def run(ctx, path):
    data = fields(path, "Flipper NFC device")
    kind = data.get("Device type", "불명")
    low = kind.lower()
    if "classic" in low:
        yield Finding("high", "MIFARE Classic 카드 사용", f"{kind}. CRYPTO1이 깨져 있어 카드 복제가 가능합니다.",
                      "MIFARE DESFire EV2/EV3 또는 동급 AES 카드로 전환하세요.")
        sectors = sorted({s for s, a, b in _trailers(data) if a in DEFAULT_KEYS or b in DEFAULT_KEYS})
        if sectors:
            yield Finding("high", "기본 섹터 키 사용", f"섹터 {', '.join(map(str, sectors))}에서 공개된 기본 키가 확인됐습니다.",
                          "카드별로 다른 키를 발급하세요.")
    elif "ultralight" in low or "ntag" in low:
        yield Finding("medium", "저비용 태그 사용", f"{kind}. 출입 인증에 쓰인다면 복제 가능성을 확인해야 합니다.",
                      "출입 통제에는 상호 인증 카드를 사용하세요.")
    elif "desfire" in low:
        yield Finding("info", "MIFARE DESFire 카드", f"{kind}. 리더가 UID만 확인하고 있지 않은지 점검하세요.")
    else:
        yield Finding("info", "카드 종류 확인 필요", f"{kind}. UID만으로 인증한다면 복제할 수 있습니다.")


MODULE = Module("nfc", "zero", "NFC", "출입카드 덤프(.nfc) 복제 위험 분석", run, (".nfc",), "card")
