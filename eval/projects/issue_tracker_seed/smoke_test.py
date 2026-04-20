from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PORT = 8769
BASE = f"http://127.0.0.1:{PORT}"
REQUIRED = [
    ROOT / "app.py",
    ROOT / "routes.py",
    ROOT / "services.py",
    ROOT / "storage.py",
    ROOT / "models.py",
    ROOT / "templates" / "index.html",
    ROOT / "static" / "app.js",
    ROOT / "static" / "style.css",
]


def request(path: str, *, method: str = "GET", body: dict | None = None, expect_error: bool = False):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read().decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            if "application/json" in ctype:
                return resp.status, json.loads(raw)
            return resp.status, raw
    except urllib.error.HTTPError as exc:
        if not expect_error:
            raise
        raw = exc.read().decode("utf-8")
        ctype = exc.headers.get("Content-Type", "")
        if "application/json" in ctype:
            return exc.code, json.loads(raw)
        return exc.code, raw


def wait_for_server() -> None:
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            status, payload = request("/health")
            if status == 200 and payload.get("status") == "ok":
                return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError("server did not become ready")


def main() -> int:
    missing = [str(path.relative_to(ROOT)) for path in REQUIRED if not path.exists()]
    if missing:
        raise RuntimeError(f"missing required files: {missing}")

    data_file = ROOT / "data" / "issues.json"
    if data_file.exists():
        data_file.unlink()

    proc = subprocess.Popen(
        [sys.executable, "app.py", "--port", str(PORT)],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        wait_for_server()

        status, html = request("/")
        assert status == 200
        assert "Issue Tracker" in html
        assert 'id="new-issue-form"' in html
        assert 'id="search-q"' in html
        assert 'id="filter-status"' in html
        assert 'id="issues"' in html
        assert '/static/app.js' in html
        assert '/static/style.css' in html

        status, js = request("/static/app.js")
        assert status == 200
        assert "fetch(" in js
        assert "new-issue-form" in js or "issues" in js
        assert len(js) >= 1200

        status, css = request("/static/style.css")
        assert status == 200
        assert "issue" in css.lower()
        assert len(css) >= 400

        status, payload = request(
            "/api/issues",
            method="POST",
            body={
                "title": "Login broken",
                "description": "Cannot sign in on mobile",
                "priority": "high",
                "assignee": "Ada",
            },
        )
        assert status in (200, 201)
        assert payload["id"] == 1

        status, payload = request(
            "/api/issues",
            method="POST",
            body={
                "title": "Docs typo",
                "description": "README has a spelling issue",
                "priority": "low",
                "assignee": "Lin",
            },
        )
        assert status in (200, 201)
        assert payload["id"] == 2

        status, issues = request("/api/issues")
        assert status == 200
        assert len(issues) == 2

        status, issues = request("/api/issues?q=login")
        assert status == 200
        assert len(issues) == 1
        assert issues[0]["title"] == "Login broken"

        status, payload = request("/api/issues/1", method="PUT", body={"assignee": "Grace", "priority": "urgent"})
        assert status == 200
        assert payload["assignee"] == "Grace"
        assert payload["priority"] == "urgent"

        status, payload = request("/api/issues/1/close", method="POST")
        assert status == 200
        assert payload["status"] == "closed"

        status, issues = request("/api/issues?status=closed")
        assert status == 200
        assert len(issues) == 1 and issues[0]["id"] == 1

        status, payload = request("/api/issues/1/reopen", method="POST")
        assert status == 200
        assert payload["status"] == "open"

        status, issues = request("/api/issues?status=open")
        assert status == 200
        assert any(issue["id"] == 1 for issue in issues)

        status, payload = request("/api/issues/2", method="DELETE")
        assert status in (200, 204)

        status, issues = request("/api/issues")
        assert status == 200
        assert len(issues) == 1 and issues[0]["id"] == 1

        status, payload = request("/api/issues", method="POST", body={"title": "   ", "description": "bad", "priority": "low", "assignee": "A"}, expect_error=True)
        assert status == 400
        assert "error" in payload

        status, payload = request("/api/missing", expect_error=True)
        assert status == 404
        assert "error" in payload

        assert data_file.exists()
        print("SMOKE_OK")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
