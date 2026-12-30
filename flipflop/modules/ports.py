"""TCP connect check of common service ports on one in-scope host."""
from concurrent.futures import ThreadPoolExecutor

from ..core import Finding, Module

PORTS = {21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS", 80: "HTTP", 110: "POP3",
         139: "NetBIOS", 143: "IMAP", 443: "HTTPS", 445: "SMB", 1433: "MSSQL", 1521: "Oracle",
         2375: "Docker API", 3306: "MySQL", 3389: "RDP", 5432: "PostgreSQL", 5900: "VNC",
         6379: "Redis", 8080: "HTTP", 8443: "HTTPS", 9200: "Elasticsearch", 27017: "MongoDB"}
RISKY = {21: "medium", 23: "high", 2375: "high", 5900: "medium", 6379: "medium",
         9200: "medium", 27017: "medium"}


def run(ctx, target):
    def probe(port):
        try:
            ctx.connect(target.host, port, 1.5).close()
            return True
        except (ConnectionRefusedError, TimeoutError):
            return False

    ports = [target.port] if target.port else list(PORTS)
    with ThreadPoolExecutor(16) as pool:
        opened = [p for p, up in zip(ports, pool.map(probe, ports)) if up]
    for port in opened:
        yield Finding(RISKY.get(port, "info"), f"열린 포트 {port}/tcp",
                      f"일반적인 용도: {PORTS.get(port, '불명')}. 실제 서비스는 확인하지 않았습니다.",
                      "불필요하면 닫고, 필요하면 접근 출발지를 제한하세요." if port in RISKY else "")
    if not opened:
        yield Finding("info", "열린 포트 없음", f"{len(ports)}개 포트를 확인했습니다.")


MODULE = Module("ports", "one", "Port Check", "주요 TCP 포트 연결 확인", run, icon="ports")
