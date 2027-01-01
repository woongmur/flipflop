"""Operator dashboard front end: a live dark console in the browser.

Loopback + token like the phone UI, but instead of the 256x144 canvas it serves
a real dashboard backed by console.py — scope, hardware, audit and findings on
the right; recon actions in the centre. On the PC/desktop image, open it
full-screen (kiosk) in a browser and it reads like a proper operator console;
the same page works on a phone. Pure stdlib http.server.
"""
from __future__ import annotations

import hmac
import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import console

PAGE = __import__("pathlib").Path(__file__).parent / "web" / "dashboard.html"


def make_server(eng, port: int = 8770) -> tuple[ThreadingHTTPServer, str]:
    token = secrets.token_urlsafe(24)
    page = PAGE.read_text(encoding="utf-8").replace("__TOKEN__", token).encode()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):               # keep the console quiet
            pass

        def _send(self, status, body=b"", kind="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; style-src 'unsafe-inline'; "
                             "script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _ok(self):
            sent = self.headers.get("X-Token", "").encode("latin-1", "replace")
            return hmac.compare_digest(sent, token.encode())

        def do_GET(self):
            if self.path == "/":
                self._send(200, page, "text/html; charset=utf-8")
            elif self.path == "/api/state":
                if not self._ok():
                    return self._send(403)
                self._send(200, json.dumps(console.snapshot(eng), ensure_ascii=False).encode())
            else:
                self._send(404)

        def do_POST(self):
            if not self._ok():
                return self._send(403)
            if self.path != "/api/action":
                return self._send(404)
            length = min(int(self.headers.get("Content-Length") or 0), 2048)
            try:
                req = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                req = {}
            fn = console.ACTIONS.get(req.get("name"))
            if fn is None:
                return self._send(400, json.dumps({"ok": False, "error": "알 수 없는 액션"}).encode())
            kw = {}
            if req.get("name") == "subghz_scan" and req.get("freq"):
                kw["freq"] = str(req["freq"])[:12]
            try:
                body = {"ok": True, "result": fn(eng, **kw)}
            except Exception as exc:              # module errors surface as a message
                body = {"ok": False, "error": str(exc)}
            self._send(200, json.dumps(body, ensure_ascii=False).encode())

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    return server, f"http://127.0.0.1:{port}/"
