"""Engagement workspace, module contract and the guarded network gateway."""
from __future__ import annotations

import datetime as dt
import importlib
import json
import os
import pkgutil
import shutil
import socket
import threading
import time
from dataclasses import asdict, dataclass
from importlib.metadata import entry_points
from pathlib import Path
from typing import Callable, Iterator
from urllib.parse import urlsplit

from .audit import AuditLog
from .scope import TEMPLATE, Scope, ScopeError

# Demo captures shipped with FLIPFLOP, so the ZERO modules have something to open
# the moment you turn it on. Seeded into an empty captures/ folder on first run.
SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def _seed_samples(captures: Path) -> None:
    if not SAMPLES.is_dir():
        return
    captures.mkdir(parents=True, exist_ok=True)
    if any(captures.iterdir()):          # only seed an empty folder; never overwrite
        return
    for src in SAMPLES.iterdir():
        if src.is_file():
            try:
                shutil.copy2(src, captures / src.name)
            except OSError:
                pass

SEVERITIES = ("high", "medium", "low", "info")
MAX_CAPTURE = 5 * 1024 * 1024


def clean(text: object) -> str:
    """Neutralize control characters: targets and captures are untrusted."""
    return "".join(c if c.isprintable() else " " for c in str(text))[:500]


@dataclass
class Finding:
    severity: str
    title: str
    detail: str = ""
    fix: str = ""
    module: str = ""
    target: str = ""
    time: str = ""

    def __post_init__(self):
        if self.severity not in SEVERITIES:
            raise ValueError(f"unknown severity: {self.severity}")
        for name in ("title", "detail", "fix", "target"):
            setattr(self, name, clean(getattr(self, name)))


@dataclass(frozen=True)
class Module:
    """side "zero" takes a capture file (Path); side "one" takes a Target."""
    id: str
    side: str
    name: str
    help: str
    run: Callable[["Context", object], Iterator[Finding]]
    suffixes: tuple[str, ...] = ()
    icon: str = "file"


@dataclass(frozen=True)
class Target:
    host: str
    port: int | None
    scheme: str
    path: str = "/"

    @classmethod
    def parse(cls, text: str) -> "Target":
        text = text.strip()
        try:
            if text.count(":") > 1 and "[" not in text and "://" not in text:
                text = f"[{text}]"
            url = urlsplit(text if "://" in text else f"tcp://{text}")
            port = url.port
        except ValueError as exc:
            raise ValueError(f"잘못된 대상: {clean(text)}") from exc
        if (not url.hostname or url.scheme not in ("tcp", "http", "https")
                or url.username is not None or not text.isprintable() or " " in text):
            raise ValueError(f"잘못된 대상: {clean(text)}")
        path = (url.path or "/") + (f"?{url.query}" if url.query else "")
        return cls(url.hostname, port, url.scheme, path)


class Context:
    """What a module gets. `connect` is the only supported way to the network."""

    def __init__(self, engagement: "Engagement", module: Module):
        self.engagement, self.module = engagement, module
        self._lock, self._next = threading.Lock(), 0.0

    def _allow(self, action: str, host: str, port: int) -> str:
        """Check scope, wait for a rate slot, log, and return the address to use."""
        scope, audit = self.engagement.scope, self.engagement.audit
        address = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)[0][4][0]
        try:
            scope.require_active()
            scope.check(host, address)
        except ScopeError as exc:
            audit.write("blocked", module=self.module.id, host=host, address=address,
                        port=port, reason=str(exc))
            raise
        with self._lock:
            now = time.monotonic()
            slot = max(now, self._next)
            self._next = slot + 1 / scope.rate
        time.sleep(max(0, slot - now))
        audit.write(action, module=self.module.id, host=host, address=address, port=port)
        return address

    def connect(self, host: str, port: int, timeout: float = 5) -> socket.socket:
        # Dial the address that was checked, so DNS cannot change in between.
        return socket.create_connection((self._allow("connect", host, port), port), timeout)

    def ping(self, host: str, timeout: float = 2) -> float | None:
        """Round-trip seconds, or None. Uses ICMP sockets that need no root."""
        address = self._allow("ping", host, 0)
        v6 = ":" in address
        proto = socket.IPPROTO_ICMPV6 if v6 else socket.IPPROTO_ICMP
        with socket.socket(socket.AF_INET6 if v6 else socket.AF_INET, socket.SOCK_DGRAM, proto) as sock:
            sock.settimeout(timeout)
            body = os.urandom(16)
            # The kernel fills in the identifier and checksum for this socket type.
            packet = bytes([128 if v6 else 8, 0, 0, 0, 0, 0, 0, 1]) + body
            start = time.monotonic()
            try:
                sock.sendto(packet, (address, 0))
                while sock.recvfrom(1024)[0][8:] != body:
                    pass
            except OSError:  # timeout or unreachable
                return None
            return time.monotonic() - start


class Engagement:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.scope = Scope.load(self.root / "engagement.toml")
        self.audit = AuditLog(self.root / "audit.jsonl")
        self.captures = self.root / "captures"
        _seed_samples(self.captures)

    @staticmethod
    def init(root: Path) -> Path:
        root = Path(root)
        _seed_samples(root / "captures")
        today = dt.date.today()
        path = root / "engagement.toml"
        with path.open("x", encoding="utf-8") as fh:
            fh.write(TEMPLATE.format(today=today, end=today + dt.timedelta(days=365)))
        return path

    def capture_files(self, module: Module) -> list[Path]:
        if not self.captures.is_dir():
            return []
        return sorted(p for p in self.captures.iterdir()
                      if p.is_file() and p.suffix.lower() in module.suffixes)

    def run(self, module: Module, target: str) -> Iterator[Finding]:
        """Run a module, saving each finding as it is produced."""
        self.audit.write("run", module=module.id, target=target)
        status = "error"
        try:
            if module.side == "one":
                self.scope.require_active()
                arg: object = Target.parse(target)
            else:
                arg = Path(target)
                if arg.stat().st_size > MAX_CAPTURE:
                    raise ValueError("캡처 파일이 너무 큽니다 (최대 5 MB)")
            for finding in module.run(Context(self, module), arg):
                finding.module, finding.target = module.id, clean(target)
                finding.time = dt.datetime.now(dt.timezone.utc).isoformat()
                with (self.root / "findings.jsonl").open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(asdict(finding), ensure_ascii=False) + "\n")
                yield finding
            status = "ok"
        finally:
            self.audit.write("done", module=module.id, target=target, status=status)

    def sweep(self, progress=None, limit: int = 256, networks=None, hosts=None) -> list[tuple[str, str]]:
        """Ping every in-scope address and return live (host, "12 ms") pairs.

        No target to pick, no capture to load: this is the "turn it on and it
        works" recon. It still runs through the same scope check, rate limit and
        audit log as any module, so nothing outside the engagement is touched —
        even a `networks` the caller passes (e.g. the device's own subnet) is
        probed only where it falls inside the engagement scope.
        """
        self.scope.require_active()
        try:                                  # unprivileged ICMP (Pi, PC, rooted chroot)
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP).close()
        except OSError as exc:
            raise OSError("이 환경에선 ICMP 핑을 쓸 수 없습니다. "
                          "루팅폰은 --root로 실행하거나 파이/PC에서 쓰세요.") from exc
        if networks is None:
            nets, names = self.scope.networks, sorted(self.scope.hosts)
        else:
            nets, names = networks, sorted(hosts) if hosts else []
        recon = Module(id="recon", side="one", name="정찰", help="",
                       run=lambda *a: iter(()), icon="target")
        ctx = Context(self, recon)
        addrs: list[str] = []
        for net in nets:
            for ip in net.hosts():
                addrs.append(str(ip))
                if len(addrs) >= limit:
                    break
            if len(addrs) >= limit:
                break
        addrs += names                        # named hosts, resolved at ping time
        order = {a: i for i, a in enumerate(addrs)}
        live: list[tuple[str, str]] = []
        lock, done = threading.Lock(), 0

        def probe(addr: str) -> None:
            nonlocal done
            try:
                rtt = ctx.ping(addr, timeout=1)
            except (ScopeError, OSError):     # excluded, out of scope, or unreachable
                rtt = None
            with lock:
                done += 1
                if rtt is not None:
                    live.append((addr, f"{rtt * 1000:.0f} ms"))
                if progress:
                    progress(done, len(addrs), len(live))

        threads = [threading.Thread(target=probe, args=(a,), daemon=True) for a in addrs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        live.sort(key=lambda p: order[p[0]])
        return live

    def findings(self) -> list[Finding]:
        """Latest copy of each finding, worst first."""
        path = self.root / "findings.jsonl"
        latest: dict[tuple, Finding] = {}
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                f = Finding(**json.loads(line))
                latest[f.module, f.target, f.title] = f
        return sorted(latest.values(), key=lambda f: SEVERITIES.index(f.severity))


def load_modules() -> dict[str, Module]:
    """Built-ins plus installed packages exposing a `flipflop.modules` entry point."""
    from . import modules as package
    found = [importlib.import_module(f"{package.__name__}.{m.name}").MODULE
             for m in pkgutil.iter_modules(package.__path__)]
    found += [ep.load() for ep in entry_points(group="flipflop.modules")]
    table: dict[str, Module] = {}
    for module in found:
        if module.id in table or module.side not in ("zero", "one"):
            raise ValueError(f"잘못되었거나 중복된 모듈: {module.id}")
        table[module.id] = module
    return dict(sorted(table.items()))
