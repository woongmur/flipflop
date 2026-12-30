"""Engagement scope: who authorized what, where, and until when."""
from __future__ import annotations

import datetime as dt
import ipaddress
from dataclasses import dataclass, field
from pathlib import Path

try:                      # Python 3.11+ ships a TOML reader in the stdlib.
    import tomllib
except ModuleNotFoundError:   # 3.9/3.10 (e.g. ArkOS on RK3326 handhelds): the
    import tomli as tomllib   # drop-in backport, installed by os/install.sh.

TEMPLATE = '''# 승인된 계약 범위만 적으세요. 여기에 없는 대상은 코어가 차단합니다.
name = "새 프로젝트"
client = ""
authorization = ""          # 계약/승인 문서 번호. 비어 있으면 네트워크 모듈이 실행되지 않습니다.
start = {today}
end = {end}

networks = []               # 예: ["10.10.0.0/24"]
hosts = []                  # 예: ["app.example.com"]  (정확히 일치하는 이름만)
exclude = []                # 예: ["10.10.0.1"]  항상 우선 적용
targets = []                # UI 메뉴에 표시할 대상. 예: ["10.10.0.5", "https://app.example.com"]
devices = []                # 진단폰으로 만들 회사 소유 폰의 시리얼/UDID
max_connections_per_second = 20
'''


class ScopeError(Exception):
    """The requested action is not covered by the engagement."""


def _ip(value: str):
    ip = ipaddress.ip_address(value)
    return getattr(ip, "ipv4_mapped", None) or ip


@dataclass
class Scope:
    name: str
    client: str = ""
    authorization: str = ""
    start: dt.date | None = None
    end: dt.date | None = None
    networks: list = field(default_factory=list)
    hosts: set[str] = field(default_factory=set)
    exclude: list = field(default_factory=list)
    targets: list[str] = field(default_factory=list)
    devices: set[str] = field(default_factory=set)
    rate: float = 20

    @classmethod
    def load(cls, path: Path) -> "Scope":
        try:
            raw = tomllib.loads(path.read_text(encoding="utf-8"))
            nets = [ipaddress.ip_network(n) for n in raw.get("networks", [])]
            excl = [ipaddress.ip_network(n) for n in raw.get("exclude", [])]
            rate = float(raw.get("max_connections_per_second", 20))
            for key in ("start", "end"):
                if type(raw.get(key)) is not dt.date:
                    raise ValueError(f"{key}는 YYYY-MM-DD 날짜여야 합니다")
            if not rate > 0:
                raise ValueError("max_connections_per_second는 0보다 커야 합니다")
        except FileNotFoundError:
            raise ScopeError(f"{path} 없음: 먼저 'flipflop init'을 실행하세요") from None
        except (ValueError, TypeError) as exc:
            raise ScopeError(f"{path.name} 오류: {exc}") from exc
        return cls(
            name=str(raw.get("name", "")), client=str(raw.get("client", "")),
            authorization=str(raw.get("authorization", "")).strip(),
            start=raw["start"], end=raw["end"], networks=nets,
            hosts={h.lower().rstrip(".") for h in raw.get("hosts", [])},
            exclude=excl, targets=[str(t) for t in raw.get("targets", [])], rate=rate,
            devices={str(d) for d in raw.get("devices", [])},
        )

    def require_active(self, today: dt.date | None = None) -> None:
        today = today or dt.date.today()
        if not self.authorization:
            raise ScopeError("authorization(승인 문서 번호)이 비어 있습니다")
        if self.start is None or self.end is None or not self.start <= today <= self.end:
            raise ScopeError(f"승인 기간이 아닙니다 ({self.start} ~ {self.end})")

    def check_device(self, serial: str) -> None:
        if serial not in self.devices:
            raise ScopeError(f"{serial}: engagement.toml의 devices에 등록되지 않은 폰입니다")

    def check(self, host: str, address: str) -> None:
        """Check the address really being dialled, not only the name typed."""
        ip = _ip(address)
        if any(ip in net for net in self.exclude):
            raise ScopeError(f"{host} ({ip}): 제외 대상입니다")
        if host.lower().rstrip(".") in self.hosts or any(ip in net for net in self.networks):
            return
        raise ScopeError(f"{host} ({ip}): 승인 범위 밖입니다")
