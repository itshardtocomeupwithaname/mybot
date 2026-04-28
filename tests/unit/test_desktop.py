from __future__ import annotations

import json
from pathlib import Path

from mybot.tools.desktop import api, windows


def test_run_open_url_uses_webbrowser(monkeypatch, tmp_workdir: Path):
    monkeypatch.setattr(api.platform, "system", lambda: "Windows")
    opened: list[str] = []
    monkeypatch.setattr(windows.webbrowser, "open", lambda url: opened.append(url) or True)

    result = json.loads(api.run_open_url(tmp_workdir, url="https://example.com"))

    assert opened == ["https://example.com"]
    assert result["ok"] is True


def test_run_open_app_uses_subprocess(monkeypatch, tmp_workdir: Path):
    monkeypatch.setattr(api.platform, "system", lambda: "Windows")

    class _Proc:
        pid = 4321

    calls: list[list[str]] = []
    monkeypatch.setattr(windows.subprocess, "Popen", lambda command: calls.append(command) or _Proc())

    result = json.loads(api.run_open_app(tmp_workdir, app="notepad", args=["a.txt"]))

    assert calls == [["notepad", "a.txt"]]
    assert result["pid"] == 4321


def test_run_screenshot_saves_image_and_returns_metadata(monkeypatch, tmp_workdir: Path):
    monkeypatch.setattr(api.platform, "system", lambda: "Windows")

    class _Image:
        size = (1280, 720)

        def save(self, path):
            Path(path).write_bytes(b"png")

    class _Grab:
        @staticmethod
        def grab(all_screens=True):
            return _Image()

    monkeypatch.setattr(windows, "_image_grab", lambda: _Grab)

    result = json.loads(api.run_screenshot(tmp_workdir, target="screen"))

    assert result["ok"] is True
    assert result["kind"] == "desktop.screenshot"
    assert (tmp_workdir / result["path"]).is_file()


def test_list_windows_filters_visible_non_empty_titles(monkeypatch):
    class _Gui:
        @staticmethod
        def GetForegroundWindow():
            return 2

        @staticmethod
        def IsWindowVisible(hwnd):
            return hwnd != 3

        @staticmethod
        def GetWindowText(hwnd):
            return {1: "", 2: "Notes", 3: "Hidden"}[hwnd]

        @staticmethod
        def EnumWindows(callback, extra):
            for hwnd in (1, 2, 3):
                callback(hwnd, extra)

    class _Process:
        @staticmethod
        def GetWindowThreadProcessId(hwnd):
            return 0, hwnd * 10

    monkeypatch.setattr(windows, "_window_api", lambda: (_Gui, _Process))
    monkeypatch.setattr(windows, "_process_name", lambda pid: f"proc-{pid}")

    result = windows.list_windows()

    assert result == [
        {
            "window_id": "2",
            "title": "Notes",
            "pid": 20,
            "process_name": "proc-20",
            "is_foreground": True,
        }
    ]


def test_focus_window_by_title(monkeypatch):
    calls: list[tuple[str, int, int | None]] = []

    class _Gui:
        @staticmethod
        def GetWindowText(hwnd):
            return "Notes"

        @staticmethod
        def ShowWindow(hwnd, flag):
            calls.append(("show", hwnd, flag))

        @staticmethod
        def SetForegroundWindow(hwnd):
            calls.append(("focus", hwnd, None))

    monkeypatch.setattr(windows, "_window_api", lambda: (_Gui, object()))
    monkeypatch.setattr(
        windows,
        "list_windows",
        lambda title_contains=None: [{"window_id": "22", "title": "Notes"}],
    )

    result = windows.focus_window(title_contains="note")

    assert calls == [("show", 22, 9), ("focus", 22, None)]
    assert result["window_id"] == "22"


def test_type_text_uses_write_for_ascii(monkeypatch):
    class _Keyboard:
        def __init__(self):
            self.calls: list[tuple[str, tuple, dict]] = []

        def write(self, text, interval=0):
            self.calls.append(("write", (text,), {"interval": interval}))

        def hotkey(self, *keys):
            self.calls.append(("hotkey", keys, {}))

    keyboard = _Keyboard()
    monkeypatch.setattr(windows, "_keyboard_api", lambda: keyboard)

    result = windows.type_text(text="hello", interval_ms=25)

    assert keyboard.calls == [("write", ("hello",), {"interval": 0.025})]
    assert result["mode"] == "write"


def test_type_text_uses_clipboard_for_unicode(monkeypatch):
    class _Keyboard:
        def __init__(self):
            self.calls: list[tuple[str, tuple]] = []

        def write(self, text, interval=0):
            self.calls.append(("write", (text,)))

        def hotkey(self, *keys):
            self.calls.append(("hotkey", keys))

    keyboard = _Keyboard()
    copied: list[str] = []
    monkeypatch.setattr(windows, "_keyboard_api", lambda: keyboard)
    monkeypatch.setattr(windows, "_clipboard_copy", copied.append)

    result = windows.type_text(text="你好", interval_ms=0)

    assert copied == ["你好"]
    assert keyboard.calls == [("hotkey", ("ctrl", "v"))]
    assert result["mode"] == "paste"
