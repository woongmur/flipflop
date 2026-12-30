"""ICMP echo: one host in detail, or a sweep of an in-scope network."""
import ipaddress
from concurrent.futures import ThreadPoolExecutor

from ..core import Finding, Module
from ..scope import ScopeError

MAX_SWEEP = 1024


def run(ctx, target):
    if target.scheme == "tcp" and target.path[1:].isdigit():
        yield from _sweep(ctx, ipaddress.ip_network(target.host + target.path, strict=False))
        return
    times = [ctx.ping(target.host) for _ in range(4)]
    got = [t for t in times if t is not None]
    if got:
        yield Finding("info", "ICMP 응답 있음", f"{len(got)}/4회, 평균 {sum(got) / len(got) * 1000:.1f} ms")
    else:
        yield Finding("info", "ICMP 응답 없음", "꺼져 있거나 ICMP를 차단합니다. 포트 확인도 해 보세요.")


def _sweep(ctx, net):
    if net.num_addresses > MAX_SWEEP:
        raise ValueError(f"한 번에 {MAX_SWEEP}개 주소까지 확인합니다")

    def probe(ip):
        try:
            return ctx.ping(str(ip), 1) is not None
        except ScopeError:  # excluded addresses are skipped and logged
            return None

    hosts = list(net.hosts())
    with ThreadPoolExecutor(32) as pool:
        results = list(pool.map(probe, hosts))
    skipped = results.count(None)
    if skipped == len(hosts):
        raise ScopeError(f"{net}: 승인 범위 밖입니다")
    for ip, up in zip(hosts, results):
        if up:
            yield Finding("info", f"살아 있는 호스트 {ip}", "ICMP에 응답했습니다.")
    yield Finding("info", f"대역 확인 완료 {net}", f"응답 {results.count(True)}개, 범위 밖이라 건너뜀 {skipped}개")


MODULE = Module("ping", "one", "Ping", "ICMP 응답 확인, 대역(CIDR) 스캔", run, icon="target")
