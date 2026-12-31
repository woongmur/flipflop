"""Engagement scope: who authorized what, where, and until when."""
from __future__ import annotations

import datetime as dt
import ipaddress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

try:                      # Python 3.11+ ships a TOML reader in the stdlib.
    import tomllib
except ModuleNotFoundError:   # 3.9/3.10 (e.g. ArkOS on RK3326 handhelds): the
    import tomli as tomllib   # drop-in backport, installed by os/install.sh.

TEMPLATE = '''# 비워두면 자유 모드입니다: 범위 제한 없이 켜면 바로 씁니다.
# 아래에 대상을 넣으면 그때부터 그 범위만 허용하고, 나머지는 코어가 차단합니다.
# 보통은 손으로 고치지 말고 화면의 "승인 범위" 메뉴에서 설정하세요 — 이 파일이 자동으로 갱신됩니다.
name = "FLIPFLOP"
client = ""
authorization = ""          # 계약/승인 문서 번호. 대상을 적을 땐 같이 채워두세요.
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

    @property
    def free(self) -> bool:
        """No targets configured yet: run freely (self-check / lab) with no gate,
        but still honour `exclude` and still write every action to the audit log.
        Fill in any of networks/hosts/targets (via the "승인 범위" screen) and the
        engagement becomes a strict, date-bounded, authorized scope."""
        return not (self.networks or self.hosts or self.targets)

    def require_active(self, today: dt.date | None = None) -> None:
        # Free mode runs unrestricted. A scoped engagement is gated by WHERE (the
        # targets, enforced in check()) and WHEN (this date window); the
        # authorization number is recorded and shown, not a hard gate.
        if self.free:
            return
        today = today or dt.date.today()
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
        if self.free:                 # no scope set: allow (exclude still applies above)
            return
        if host.lower().rstrip(".") in self.hosts or any(ip in net for net in self.networks):
            return
        raise ScopeError(f"{host} ({ip}): 승인 범위 밖입니다")

    # --- editing from the UI -------------------------------------------------

    def add_target(self, text: str) -> str:
        """Add one network/host/IP typed on the "승인 범위" screen. Returns a short
        note on what it became. A CIDR or IP joins `networks`; anything else joins
        `hosts` (and, either way, `targets` so it shows up in the ZERO/ONE menus)."""
        text = text.strip()
        if not text:
            raise ValueError("빈 값입니다")
        base = text.rstrip("/")
        try:
            net = ipaddress.ip_network(base, strict=False)   # CIDR, or a bare IP → /32
            if net not in self.networks:
                self.networks.append(net)
            note = f"대역 {net} 추가"
        except ValueError:
            name = base.split("://")[-1].split("/")[0].split(":")[0].lower().rstrip(".")
            if not name:
                raise ValueError("호스트 이름이 비었습니다")
            self.hosts.add(name)
            note = f"호스트 {name} 추가"
        if text not in self.targets:
            self.targets.append(text)
        return note

    def add_exclude(self, text: str) -> str:
        net = ipaddress.ip_network(text.strip(), strict=False)
        if net not in self.exclude:
            self.exclude.append(net)
        return f"제외 {net} 추가"

    def save(self, path: Path) -> None:
        """Write the scope back to engagement.toml, so the UI never needs a text editor."""
        def esc(s: object) -> str:
            return str(s).replace("\\", "\\\\").replace('"', '\\"')

        def arr(items: Iterable) -> str:
            return "[" + ", ".join(f'"{esc(x)}"' for x in items) + "]"

        start = self.start or dt.date.today()
        end = self.end or (dt.date.today() + dt.timedelta(days=365))
        path.write_text(
            '# 화면의 "승인 범위" 메뉴에서 설정하면 이 파일이 자동으로 갱신됩니다.\n'
            "# 전부 비어 있으면 자유 모드(범위 제한 없음). 대상을 넣으면 그 범위만 허용합니다.\n"
            f'name = "{esc(self.name)}"\n'
            f'client = "{esc(self.client)}"\n'
            f'authorization = "{esc(self.authorization)}"\n'
            f"start = {start}\n"
            f"end = {end}\n\n"
            f"networks = {arr(str(n) for n in self.networks)}\n"
            f"hosts = {arr(sorted(self.hosts))}\n"
            f"exclude = {arr(str(n) for n in self.exclude)}\n"
            f"targets = {arr(self.targets)}\n"
            f"devices = {arr(sorted(self.devices))}\n"
            f"max_connections_per_second = {int(self.rate)}\n",
            encoding="utf-8")
