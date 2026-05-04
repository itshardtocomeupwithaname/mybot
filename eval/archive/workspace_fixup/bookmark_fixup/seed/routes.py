from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse

from store import create_bookmark, load_bookmarks


def _send(handler, code, payload):
    raw = json.dumps(payload).encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(raw)))
    handler.end_headers()
    handler.wfile.write(raw)


def _body(handler):
    length = int(handler.headers.get("Content-Length") or 0)
    raw = handler.rfile.read(length) if length else b"{}"
    return json.loads(raw.decode("utf-8") or "{}")


class BookmarkHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            return _send(self, 200, {"status": "ok"})
        if parsed.path == "/bookmarks":
            return _send(self, 200, load_bookmarks())
        return _send(self, 404, {"error": "not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/bookmarks":
            data = _body(self)
            bookmark = create_bookmark(data)
            return _send(self, 200, bookmark)
        return _send(self, 404, {"error": "not found"})

    def do_DELETE(self):
        return _send(self, 404, {"error": "not found"})
