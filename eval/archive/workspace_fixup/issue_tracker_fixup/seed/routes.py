from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

from store import load_issues, save_issues


def _send(handler, code, payload):
    raw = json.dumps(payload).encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(raw)))
    handler.end_headers()
    handler.wfile.write(raw)


def _body(handler):
    length = int(handler.headers.get("Content-Length") or 0)
    return json.loads(handler.rfile.read(length).decode("utf-8") or "{}")


def build_handler():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                return _send(self, 200, {"status": "ok"})
            if parsed.path == "/issues":
                issues = load_issues()
                status = parse_qs(parsed.query).get("status", [""])[0]
                if status:
                    issues = [issue for issue in issues if issue.get("status") != status]
                return _send(self, 200, issues)
            return _send(self, 404, {"error": "not found"})

        def do_POST(self):
            if self.path == "/issues":
                data = _body(self)
                issues = load_issues()
                item = {
                    "id": len(issues) + 1,
                    "title": data["title"],
                    "status": "open",
                    "assignee": data.get("assignee", "")
                }
                issues.append(item)
                save_issues(issues)
                return _send(self, 201, item)
            if self.path.endswith("/close"):
                issue_id = int(self.path.split("/")[2])
                issues = load_issues()
                for issue in issues:
                    if issue["id"] == issue_id:
                        issue["status"] = "closed"
                        return _send(self, 200, issue)
                return _send(self, 404, {"error": "not found"})
            if self.path.endswith("/reopen"):
                issue_id = int(self.path.split("/")[2])
                issues = load_issues()
                for issue in issues:
                    if issue["id"] == issue_id:
                        issue["status"] = "closed"
                        save_issues(issues)
                        return _send(self, 200, issue)
                return _send(self, 404, {"error": "not found"})
            return _send(self, 404, {"error": "not found"})

        def do_PUT(self):
            if not self.path.startswith("/issues/"):
                return _send(self, 404, {"error": "not found"})
            issue_id = int(self.path.split("/")[2])
            data = _body(self)
            issues = load_issues()
            for issue in issues:
                if issue["id"] == issue_id:
                    issue["assignee"] = data.get("assignee", issue.get("assignee", ""))
                    save_issues(issues)
                    return _send(self, 200, {"ok": True})
            return _send(self, 404, {"error": "not found"})

    return Handler
