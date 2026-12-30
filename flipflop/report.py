"""Markdown report built from saved findings."""
import datetime as dt
import html
import re

from .core import SEVERITIES, Engagement

LABEL = {"high": "높음", "medium": "중간", "low": "낮음", "info": "정보"}


def _md(text: str) -> str:
    return re.sub(r"([\\`*_\[\]|#!])", r"\\\1", html.escape(text, quote=False))


def build(eng: Engagement) -> str:
    s, findings = eng.scope, eng.findings()
    count, head = eng.audit.verify()
    out = [f"# {_md(s.name)} 점검 보고서", "",
           f"- 고객사: {_md(s.client) or '-'}", f"- 승인 문서: {_md(s.authorization) or '-'}",
           f"- 기간: {s.start} ~ {s.end}", f"- 작성일: {dt.date.today()}",
           f"- 감사 로그: {count}건, 마지막 해시 `{head}`", "",
           "| 위험도 | 건수 |", "|---|---|"]
    out += [f"| {LABEL[v]} | {sum(f.severity == v for f in findings)} |" for v in SEVERITIES]
    for i, f in enumerate(findings, 1):
        out += ["", f"## {i}. [{LABEL[f.severity]}] {_md(f.title)}", "",
                f"- 대상: {_md(f.target)}", f"- 모듈: {f.module} ({f.time[:19]} UTC)"]
        if f.detail:
            out.append(f"- 내용: {_md(f.detail)}")
        if f.fix:
            out.append(f"- 조치: {_md(f.fix)}")
    return "\n".join(out) + "\n"


def save(eng: Engagement):
    path = eng.root / "report.md"
    path.write_text(build(eng), encoding="utf-8")
    return path
