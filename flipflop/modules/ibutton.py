"""Offline review of contact key captures (.ibtn)."""
from ..core import Finding, Module
from ..flipperfile import fields


def run(ctx, path):
    data = fields(path, "Flipper iButton key")
    kind = data.get("Protocol") or data.get("Key type", "불명")
    yield Finding("high", "iButton 접촉식 키 사용", f"{kind}. 고정 ID만 전송해 복제할 수 있습니다.",
                  "암호 인증을 지원하는 키나 카드로 전환하세요.")


MODULE = Module("ibutton", "zero", "iButton", "접촉식 전자키(.ibtn) 복제 위험 분석", run, (".ibtn",), "lock")
