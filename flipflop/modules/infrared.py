"""Offline review of infrared remote captures (.ir)."""
from ..core import Finding, Module
from ..flipperfile import fields


def run(ctx, path):
    fields(path, "IR signals file")
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    names = [line.split(":", 1)[1].strip() for line in lines if line.startswith("name:")]
    yield Finding("low", "인증 없는 적외선 제어", f"신호 {len(names)}개: {', '.join(names[:12])}",
                  "회의실, 사이니지 등 중요한 장비라면 적외선 수신을 끄거나 가리세요.")


MODULE = Module("infrared", "zero", "Infrared", "리모컨 신호(.ir) 확인", run, (".ir",), "radio")
