from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PORT = 8784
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
            if resp.status == 204:
                return 204, None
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
    data_file = ROOT / "data" / "contacts.json"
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

        status, created = request("/contacts", method="POST", body={"name": "Ada", "email": "ada@example.com", "tags": ["friend"]})
        assert status == 201
        assert created["id"] == 1
        assert created["name"] == "Ada"
        assert created["tags"] == ["friend"]

        status, conflict = request("/contacts", method="POST", body={"name": "Ada", "email": "dup@example.com"}, expect_error=True)
        assert status == 409
        assert "error" in conflict

        status, bad = request("/contacts", method="POST", body={"email": "no-name@example.com"}, expect_error=True)
        assert status == 400
        assert "error" in bad

        status, contact = request("/contacts/1")
        assert status == 200
        assert contact["email"] == "ada@example.com"

        status, missing = request("/contacts/999", expect_error=True)
        assert status == 404

        status, result = request("/contacts?tag=friend")
        assert status == 200
        assert len(result) == 1

        status, _ = request("/contacts/1", method="DELETE")
        assert status == 204

        status, missing_after_delete = request("/contacts/1", expect_error=True)
        assert status == 404

        status, not_found_route = request("/unknown", expect_error=True)
        assert status == 404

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
