"""Offline review of Flipper Zero .sub captures: can this remote be replayed?"""
from ..core import Finding, Module
from ..flipperfile import fields

# Protocols that send the same code every press.
STATIC = {"princeton", "came", "nice flo", "holtek", "holtek_ht12x", "linear", "gatetx",
          "ansonic", "smc5326", "megacode", "dooya"}
ROLLING = {"keeloq", "star line", "nice flor-s", "security+ 1.0", "security+ 2.0",
           "somfy telis", "somfy keytis", "faac slh", "came atomo", "alutech at-4n"}


def run(ctx, path):
    data = fields(path, "Flipper SubGhz")
    freq = data.get("Frequency", "0")
    mhz = f"{int(freq) / 1e6:.2f} MHz" if freq.isdigit() else "주파수 불명"
    protocol = data.get("Protocol", "RAW")
    where = f"{protocol}, {mhz}, {data.get('Bit', '?')} bit"
    if protocol.lower() in STATIC:
        yield Finding("high", "고정 코드 무선 리모컨", f"{where}. 매번 같은 코드를 보내 재전송에 취약합니다.",
                      "롤링 코드 또는 상호 인증을 쓰는 수신기로 교체하세요.")
    elif protocol.lower() in ROLLING:
        yield Finding("info", "롤링 코드 무선 리모컨", f"{where}. 단순 재전송은 막지만 구현 취약점은 별도 확인이 필요합니다.")
    elif protocol == "RAW":
        yield Finding("info", "디코딩되지 않은 RAW 신호", f"{where}. 이 파일만으로는 고정/롤링 여부를 판단할 수 없습니다.")
    else:
        yield Finding("info", "분류되지 않은 프로토콜", f"{where}. 수동 확인이 필요합니다.")


MODULE = Module("subghz", "zero", "Sub-GHz", "무선 리모컨 캡처(.sub) 재전송 위험 분석", run, (".sub",), "radio")
