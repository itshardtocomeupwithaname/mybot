from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

from store import create_contact, delete_contact, get_contact, load_contacts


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


class ContactsHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        if path == "/health":
            return _send(self, 200, {"status": "ok"})
        if path == "/contacts":
            tag = (query.get("tag") or [""])[0]
            return _send(self, 200, load_contacts(tag=tag or None))
        parts = [part for part in path.strip("/").split("/") if part]
        if len(parts) == 2 and parts[0] == "contacts":
            contact = get_contact(int(parts[1]))
            if contact is None:
                return _send(self, 404, {"error": "not found"})
            return _send(self, 200, contact)
        return _send(self, 404, {"error": "not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/contacts":
            payload = _body(self)
            name = str(payload.get("name") or "").strip()
            if not name:
                return _send(self, 400, {"error": "name is required"})
            contact, created = create_contact(payload)
            return _send(self, 201 if created else 409, contact if created else {"error": "duplicate contact"})
        return _send(self, 404, {"error": "not found"})

    def do_DELETE(self):
        parsed = urlparse(self.path)
        parts = [part for part in parsed.path.strip("/").split("/") if part]
        if len(parts) == 2 and parts[0] == "contacts":
            deleted = delete_contact(int(parts[1]))
            if deleted is None:
                return _send(self, 404, {"error": "not found"})
            self.send_response(204)
            self.end_headers()
            return
        return _send(self, 404, {"error": "not found"})
