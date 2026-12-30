"""Single GET request, then review of the response headers."""
import http.client
import ssl

from ..core import Finding, Module

HEADERS = {
    "Content-Security-Policy": ("low", "XSS 피해를 줄이도록 CSP를 설정하세요."),
    "X-Content-Type-Options": ("low", "nosniff로 설정하세요."),
    "Strict-Transport-Security": ("medium", "HTTPS 응답에 HSTS를 설정하세요."),
}


def run(ctx, target):
    tls = target.scheme == "https" or (target.scheme == "tcp" and target.port in (443, 8443))
    port = target.port or (443 if tls else 80)
    sock = ctx.connect(target.host, port)
    try:
        if tls:
            # Certificate problems are reported by the tls module.
            context = ssl._create_unverified_context()
            sock = context.wrap_socket(sock, server_hostname=target.host)
        cls = http.client.HTTPSConnection if tls else http.client.HTTPConnection
        conn = cls(target.host, port)
        conn.sock = sock
        conn.request("GET", target.path, headers={"User-Agent": "flipflop"})
        res = conn.getresponse()
        yield Finding("info", "HTTP 응답", f"{res.status} {res.reason}, Server: {res.getheader('Server', '없음')}")
        if not tls and not (res.getheader("Location") or "").startswith("https://"):
            yield Finding("medium", "암호화되지 않은 HTTP", "HTTPS로 리다이렉트하지 않습니다.", "HTTPS로 전환하세요.")
        for name, (severity, fix) in HEADERS.items():
            if not res.getheader(name) and (tls or name != "Strict-Transport-Security"):
                yield Finding(severity, f"{name} 헤더 없음", "", fix)
        for cookie in res.headers.get_all("Set-Cookie") or []:
            attrs = {p.split("=")[0].strip().lower() for p in cookie.split(";")[1:]}
            missing = [a for a in (("secure",) if tls else ()) + ("httponly", "samesite") if a not in attrs]
            if missing:
                yield Finding("low", f"쿠키 속성 누락: {cookie.split('=')[0]}", ", ".join(missing),
                              "세션 쿠키라면 Secure, HttpOnly, SameSite를 설정하세요.")
    finally:
        sock.close()


MODULE = Module("web", "one", "Web Headers", "HTTP 보안 헤더와 쿠키 점검", run, icon="web")
