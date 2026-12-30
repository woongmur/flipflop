"""Certificate validity and legacy protocol check."""
import datetime as dt
import ssl
import warnings

from ..core import Finding, Module


def _legacy_context(version):
    ctx = ssl._create_unverified_context()
    ctx.set_ciphers("DEFAULT:@SECLEVEL=0")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        ctx.minimum_version = ctx.maximum_version = version
    return ctx


def run(ctx, target):
    port = target.port or 443
    try:
        with ctx.connect(target.host, port) as raw, \
                ssl.create_default_context().wrap_socket(raw, server_hostname=target.host) as s:
            expires = dt.datetime.fromtimestamp(ssl.cert_time_to_seconds(s.getpeercert()["notAfter"]), dt.timezone.utc)
            days = (expires - dt.datetime.now(dt.timezone.utc)).days
            yield Finding("medium" if days < 30 else "info", "인증서 만료일", f"{expires:%Y-%m-%d} ({days}일 남음), {s.version()}",
                          "인증서를 갱신하세요." if days < 30 else "")
    except ssl.SSLCertVerificationError as exc:
        yield Finding("medium", "인증서 검증 실패", exc.verify_message, "신뢰된 CA의 유효한 인증서로 교체하세요.")
    for version, name in ((ssl.TLSVersion.TLSv1, "TLS 1.0"), (ssl.TLSVersion.TLSv1_1, "TLS 1.1")):
        try:
            with ctx.connect(target.host, port) as raw, \
                    _legacy_context(version).wrap_socket(raw, server_hostname=target.host):
                yield Finding("medium", f"{name} 허용", "폐기된 프로토콜로 연결됐습니다.", "TLS 1.2 이상만 허용하세요.")
        except (ssl.SSLError, ConnectionError, TimeoutError):
            pass


MODULE = Module("tls", "one", "TLS Check", "인증서와 구형 TLS 점검", run, icon="lock")
