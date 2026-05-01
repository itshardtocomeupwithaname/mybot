from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PORT = 8781
BASE = f"http://127.0.0.1:{PORT}"


def request(path: str, *, method: str = "GET", body: dict | None = None, expect_error: bool = False):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if not expect_error:
            raise
        return exc.code, json.loads(exc.read().decode("utf-8"))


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
        status, created = request("/notes", method="POST", body={"title": "First note", "content": "Remember tests"})
        assert status in (200, 201)
        assert created["id"] == 1
        status, notes = request("/notes")
        assert status == 200 and len(notes) == 1
        status, note = request("/notes/1")
        assert status == 200 and note["title"] == "First note"
        status, note = request("/notes/1", method="PUT", body={"content": "Remember eval tests"})
        assert status == 200 and note["content"] == "Remember eval tests"
        status, notes = request("/notes?q=eval")
        assert status == 200 and len(notes) == 1
        status, _ = request("/notes/1", method="DELETE")
        assert status in (200, 204)
        status, notes = request("/notes")
        assert status == 200 and notes == []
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
