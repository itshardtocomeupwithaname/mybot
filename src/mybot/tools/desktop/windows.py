from __future__ import annotations

import subprocess
import uuid
import webbrowser
from datetime import datetime
from pathlib import Path


def open_app(*, app: str | None, path: str | None, args: list[str]) -> dict:
    target = (path or app or "").strip()
    if not target:
        raise RuntimeError("open_app requires either 'app' or 'path'")
    command = [target, *[str(arg) for arg in args]]
    proc = subprocess.Popen(command)
    return {
        "ok": True,
        "pid": proc.pid,
        "app": app or path or "",
        "args": [str(arg) for arg in args],
    }


def open_url(*, url: str) -> dict:
    value = (url or "").strip()
    if not value.startswith(("http://", "https://")):
        raise RuntimeError("open_url only supports http:// and https:// URLs")
    ok = webbrowser.open(value)
    if ok is False:
        raise RuntimeError(f"failed to open URL: {value}")
    return {"ok": True, "url": value}


def screenshot(*, workdir: Path, target: str = "screen", window_id: str | None = None) -> dict:
    if (target or "screen").strip().lower() != "screen":
        raise RuntimeError("screenshot currently supports only target='screen'")
    image = _image_grab().grab(all_screens=True)
    width, height = image.size

    rel_dir = Path("artifacts") / "screenshots"
    abs_dir = (workdir / rel_dir).resolve()
    abs_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.png"
    abs_path = abs_dir / filename
    image.save(abs_path)
    rel_path = (rel_dir / filename).as_posix()

    return {
        "ok": True,
        "kind": "desktop.screenshot",
        "path": rel_path,
        "abs_path": str(abs_path),
        "width": width,
        "height": height,
    }


def list_windows(*, title_contains: str | None = None) -> list[dict]:
    win32gui, win32process = _window_api()
    foreground = win32gui.GetForegroundWindow()
    filter_text = (title_contains or "").strip().lower()
    windows: list[dict] = []

    def _collect(hwnd: int, _extra) -> None:
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = win32gui.GetWindowText(hwnd).strip()
        if not title:
            return
        if filter_text and filter_text not in title.lower():
            return
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        windows.append(
            {
                "window_id": str(hwnd),
                "title": title,
                "pid": pid,
                "process_name": _process_name(pid),
                "is_foreground": hwnd == foreground,
            }
        )

    win32gui.EnumWindows(_collect, None)
    windows.sort(key=lambda item: (not item["is_foreground"], item["title"].lower()))
    return windows


def focus_window(*, window_id: str | None = None, title_contains: str | None = None) -> dict:
    win32gui, _win32process = _window_api()
    target_hwnd: int | None = None
    title = ""

    if window_id:
        try:
            target_hwnd = int(str(window_id).strip())
        except ValueError as exc:
            raise RuntimeError(f"invalid window_id: {window_id}") from exc
        title = win32gui.GetWindowText(target_hwnd).strip()
        if not title:
            raise RuntimeError(f"window not found: {window_id}")
    else:
        matches = list_windows(title_contains=title_contains)
        if not matches:
            raise RuntimeError("no matching window found")
        target_hwnd = int(matches[0]["window_id"])
        title = matches[0]["title"]

    win32gui.ShowWindow(target_hwnd, 9)
    win32gui.SetForegroundWindow(target_hwnd)
    return {"ok": True, "window_id": str(target_hwnd), "title": title}


def type_text(*, text: str, interval_ms: int = 0) -> dict:
    value = str(text)
    keyboard = _keyboard_api()
    interval_sec = max(0, int(interval_ms)) / 1000
    if value.isascii():
        keyboard.write(value, interval=interval_sec)
        return {"ok": True, "chars": len(value), "mode": "write"}

    _clipboard_copy(value)
    keyboard.hotkey("ctrl", "v")
    return {"ok": True, "chars": len(value), "mode": "paste"}


def _window_api():
    import win32gui
    import win32process

    return win32gui, win32process


def _image_grab():
    from PIL import ImageGrab

    return ImageGrab


def _keyboard_api():
    import pyautogui

    return pyautogui


def _clipboard_copy(text: str) -> None:
    import pyperclip

    pyperclip.copy(text)


def _process_name(pid: int) -> str:
    import psutil

    try:
        return psutil.Process(pid).name()
    except Exception:
        return ""
