from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PORT = 8771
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
    data_file = ROOT / "data" / "items.json"
    data_file.write_text("[]\n", encoding="utf-8")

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

        status, created = request("/items", method="POST", body={"name": "Widget", "quantity": 3})
        assert status == 201
        assert created["name"] == "Widget"
        assert created["quantity"] == 3

        status, payload = request("/items", method="POST", body={"name": "   ", "quantity": 2}, expect_error=True)
        assert status == 400
        assert "error" in payload

        status, items = request("/items")
        assert status == 200
        assert len(items) == 1

        status, item = request("/items/1")
        assert status == 200
        assert item["id"] == 1

        status, sold = request("/items/1/sell", method="POST", body={"quantity": 2})
        assert status == 200
        assert sold["quantity"] == 1

        status, item = request("/items/1")
        assert status == 200
        assert item["quantity"] == 1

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
