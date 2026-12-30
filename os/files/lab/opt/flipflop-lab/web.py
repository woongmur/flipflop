"""DELIBERATELY VULNERABLE training target. Never deploy outside a lab."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

MANUALS = Path(__file__).parent / "manuals"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/manual":
            name = parse_qs(url.query).get("name", [""])[0]
            try:
                self.reply(200, (MANUALS / name).read_bytes())  # the bug: name is not checked
            except OSError:
                self.reply(404, b"no such manual\n")
        else:
            self.reply(200, b"FLIPFLOP device portal\n/manual?name=welcome.txt\n")

    def reply(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Set-Cookie", "session=guest")
        self.end_headers()
        self.wfile.write(body)


ThreadingHTTPServer(("", 8080), Handler).serve_forever()
