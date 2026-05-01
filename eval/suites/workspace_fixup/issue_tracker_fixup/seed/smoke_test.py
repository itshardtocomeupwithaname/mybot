from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PORT = 8782
BASE = f"http://127.0.0.1:{PORT}"


def request(path: str, *, method: str = "GET", body: dict | None = None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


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
    data_file = ROOT / "data" / "issues.json"
    data_file.write_text("[]\n", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "app.py", "--port", str(PORT)], cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    try:
        wait_for_server()
        status, created = request("/issues", method="POST", body={"title": "Fix login", "assignee": "Ada"})
        assert status == 201 and created["status"] == "open"
        status, updated = request("/issues/1", method="PUT", body={"assignee": "Grace"})
        assert status == 200 and updated["assignee"] == "Grace"
        status, payload = request("/issues/1/close", method="POST")
        assert status == 200 and payload["status"] == "closed"
        status, closed = request("/issues?status=closed")
        assert status == 200 and len(closed) == 1
        status, payload = request("/issues/1/reopen", method="POST")
        assert status == 200 and payload["status"] == "open"
        status, opened = request("/issues?status=open")
        assert status == 200 and len(opened) == 1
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
