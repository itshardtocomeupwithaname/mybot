from __future__ import annotations

import subprocess
import sys
import time
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PORT = 8783
BASE = f"http://127.0.0.1:{PORT}"


def get(path: str):
    with urllib.request.urlopen(BASE + path, timeout=5) as resp:
        return resp.status, resp.read().decode("utf-8")


def wait_for_server() -> None:
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            status, body = get("/health")
            if status == 200 and "ok" in body:
                return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError("server did not become ready")


def main() -> int:
    proc = subprocess.Popen([sys.executable, "app.py", "--port", str(PORT)], cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    try:
        wait_for_server()
        status, html = get("/")
        assert status == 200
        assert "Welcome Dashboard" in html
        assert "/static/style.css" in html
        status, css = get("/static/style.css")
        assert status == 200
        assert "font-family" in css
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
