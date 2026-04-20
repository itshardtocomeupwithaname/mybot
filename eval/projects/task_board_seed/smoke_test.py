from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
REQUIRED = [
    ROOT / "app.py",
    ROOT / "routes.py",
    ROOT / "storage.py",
    ROOT / "models.py",
    ROOT / "templates" / "index.html",
    ROOT / "static" / "app.js",
    ROOT / "static" / "style.css",
]


def request(path: str, *, method: str = "GET", body: dict | None = None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5) as resp:
        raw = resp.read()
        content_type = resp.headers.get("Content-Type", "")
        if "application/json" in content_type:
            return resp.status, json.loads(raw.decode("utf-8"))
        return resp.status, raw.decode("utf-8")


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

    data_file = ROOT / "data" / "tasks.json"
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
        assert "Task Board" in html

        status, created = request(
            "/api/tasks",
            method="POST",
            body={"title": "Ship eval", "assignee": "Ada"},
        )
        assert status in (200, 201)
        assert created["title"] == "Ship eval"
        task_id = created["id"]

        status, tasks = request("/api/tasks")
        assert status == 200
        assert any(task["title"] == "Ship eval" for task in tasks)

        status, toggled = request(f"/api/tasks/{task_id}/toggle", method="POST")
        assert status == 200
        assert toggled["done"] is True

        status, _ = request(f"/api/tasks/{task_id}", method="DELETE")
        assert status in (200, 204)

        status, tasks = request("/api/tasks")
        assert status == 200
        assert not any(task["id"] == task_id for task in tasks)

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
