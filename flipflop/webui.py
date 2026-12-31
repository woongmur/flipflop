"""Touch front end for phones. Loopback only, and every call needs the token."""
import base64
import hmac
import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .device import KEYS, Device
from .theme import PALETTE

PAGE = Path(__file__).parent / "web" / "index.html"


def make_server(device: Device, port: int) -> tuple[ThreadingHTTPServer, str]:
    device.soft_keyboard = True        # the browser gives a real keyboard; hide the drawn keypad
    token = secrets.token_urlsafe(24)
    page = PAGE.read_text(encoding="utf-8").replace("__PALETTE__", json.dumps(PALETTE)).replace("__LIT__", PALETTE[0]).encode()

    def screen() -> bytes:
        canvas = device.frame()
        return json.dumps({"frame": base64.b64encode(canvas.packed()).decode(),
                           "palette": list(canvas.palette),
                           "text": device.describe(), "busy": device.busy,
                           "typing": device.accepts_text(), "edit": device.edit_text()}).encode()

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, body=b"", kind="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                             "connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _allowed(self):
            sent = self.headers.get("X-Token", "").encode("latin-1", "replace")
            return hmac.compare_digest(sent, token.encode())

        def do_GET(self):
            if self.path == "/":
                self._send(200, page, "text/html; charset=utf-8")
            elif self.path != "/api/screen":
                self._send(404)
            elif not self._allowed():
                self._send(403)
            else:
                self._send(200, screen())

        def do_POST(self):
            if not self._allowed():
                self._send(403)
                return
            if self.path == "/api/text":
                length = min(int(self.headers.get("Content-Length") or 0), 1024)
                body = self.rfile.read(length).decode("utf-8", "replace") if length else ""
                device.type_text(body)
                self._send(200, screen())
                return
            key = self.path.removeprefix("/api/key/")
            if key not in KEYS:
                self._send(404)
            else:
                device.press(key)
                self._send(200, screen())

        def log_message(self, *args):
            pass

    # A previous FLIPFLOP may still hold the port; take the next free one, and
    # fall back to an ephemeral port, instead of crashing with "Address in use".
    server = None
    for cand in [port, *range(port + 1, port + 10), 0]:
        try:
            server = ThreadingHTTPServer(("127.0.0.1", cand), Handler)
            break
        except OSError:
            continue
    if server is None:
        raise OSError("빈 포트를 찾지 못했습니다")
    # The token sits in the fragment, which browsers never send to a server.
    return server, f"http://127.0.0.1:{server.server_port}/#{token}"
