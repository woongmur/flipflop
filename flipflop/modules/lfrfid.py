"""Offline review of 125 kHz card captures (.rfid)."""
from ..core import Finding, Module
from ..flipperfile import fields


def run(ctx, path):
    data = fields(path, "Flipper RFID key")
    kind = data.get("Key type", "불명")
    if kind.upper().startswith("FDX"):
        yield Finding("info", "동물 식별용 태그", f"{kind}. 출입 통제용이 아닙니다.")
        return
    yield Finding("high", "125 kHz 출입카드 사용", f"{kind}. 상호 인증이 없어 읽은 값으로 카드를 복제할 수 있습니다.",
                  "13.56 MHz AES 기반 카드(DESFire EV2/EV3 등)로 전환하세요.")


MODULE = Module("lfrfid", "zero", "125 kHz RFID", "저주파 출입카드(.rfid) 복제 위험 분석", run, (".rfid",), "card")
