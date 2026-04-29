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




def test_crop_screenshot_creates_cropped_image(monkeypatch, tmp_workdir: Path):
    monkeypatch.setattr(api.platform, "system", lambda: "Windows")
    source = tmp_workdir / "artifacts" / "screenshots" / "screen.png"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"ignored")

    class _ImageObj:
        size = (400, 300)

        def crop(self, box):
            assert box == (10, 20, 110, 70)

            class _Cropped:
                def save(self, path):
                    Path(path).write_bytes(b"crop")

            return _Cropped()

    class _ImageModule:
        @staticmethod
        def open(path):
            assert Path(path) == source.resolve()
            return _ImageObj()

    monkeypatch.setattr(windows, "_image", lambda: _ImageModule)

    result = json.loads(
        api.run_crop_screenshot(
            tmp_workdir,
            path="artifacts/screenshots/screen.png",
            x=10,
            y=20,
            width=100,
            height=50,
        )
    )

    assert result["ok"] is True
    assert result["kind"] == "desktop.crop"
    assert (tmp_workdir / result["path"]).is_file()


def test_ocr_screenshot_returns_normalized_blocks(monkeypatch, tmp_workdir: Path):
    monkeypatch.setattr(api.platform, "system", lambda: "Windows")
    source = tmp_workdir / "artifacts" / "screenshots" / "screen.png"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"png")

    monkeypatch.setattr(
        windows,
        "_ocr_provider",
        lambda: (lambda path: [([[10, 20], [50, 20], [50, 40], [10, 40]], "发送", 0.95)]),
    )

    result = json.loads(api.run_ocr_screenshot(tmp_workdir, path="artifacts/screenshots/screen.png"))

    assert result["ok"] is True
    assert result["blocks"][0]["text"] == "发送"
    assert result["blocks"][0]["center_x"] == 30
    assert result["blocks"][0]["center_y"] == 30


def test_locate_text_supports_contains_and_index(monkeypatch, tmp_workdir: Path):
    monkeypatch.setattr(api.platform, "system", lambda: "Windows")
    source = tmp_workdir / "artifacts" / "screenshots" / "screen.png"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"png")

    monkeypatch.setattr(
        windows,
        "_ocr_provider",
        lambda: (
            lambda path: [
                ([[0, 0], [20, 0], [20, 10], [0, 10]], "发送消息", 0.9),
                ([[0, 20], [20, 20], [20, 30], [0, 30]], "发送给好友", 0.92),
            ]
        ),
    )

    result = json.loads(
        api.run_locate_text(
            tmp_workdir,
            path="artifacts/screenshots/screen.png",
            query="发送",
            match_mode="contains",
            index=1,
        )
    )

    assert len(result["matches"]) == 2
    assert result["match"]["text"] == "发送给好友"


def test_click_text_clicks_center_of_match(monkeypatch, tmp_workdir: Path):
    monkeypatch.setattr(api.platform, "system", lambda: "Windows")
    source = tmp_workdir / "artifacts" / "screenshots" / "screen.png"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"png")

    monkeypatch.setattr(
        windows,
        "_ocr_provider",
        lambda: (lambda path: [([[10, 20], [50, 20], [50, 40], [10, 40]], "发送", 0.95)]),
    )
    click_calls: list[tuple[int, int, str, int]] = []
    monkeypatch.setattr(
        windows,
        "_click_xy",
        lambda x, y, button="left", clicks=1: click_calls.append((x, y, button, clicks)),
    )

    result = json.loads(
        api.run_click_text(
            tmp_workdir,
            path="artifacts/screenshots/screen.png",
            query="发送",
            button="right",
            clicks=2,
        )
    )

    assert result["ok"] is True
    assert result["clicked_text"] == "发送"
    assert click_calls == [(30, 30, "right", 2)]


def test_click_supports_window_relative_coordinates(monkeypatch):
    click_calls: list[tuple[int, int, str, int]] = []

    class _Gui:
        @staticmethod
        def GetWindowText(hwnd):
            return "Dialog"

        @staticmethod
        def GetWindowRect(hwnd):
            return (100, 200, 400, 500)

    monkeypatch.setattr(windows, "_window_api", lambda: (_Gui, object()))
    monkeypatch.setattr(
        windows,
        "_click_xy",
        lambda x, y, button="left", clicks=1: click_calls.append((x, y, button, clicks)),
    )

    result = windows.click(x=10, y=20, relative_to="window", window_id="22", button="middle", clicks=2)

    assert result["screen_x"] == 110
    assert result["screen_y"] == 220
    assert result["window_id"] == "22"
    assert click_calls == [(110, 220, "middle", 2)]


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


def test_press_keys_uses_hotkey(monkeypatch):
    class _Keyboard:
        def __init__(self):
            self.calls: list[tuple[str, tuple]] = []

        def hotkey(self, *keys):
            self.calls.append(("hotkey", keys))

    keyboard = _Keyboard()
    monkeypatch.setattr(windows, "_keyboard_api", lambda: keyboard)

    result = windows.press_keys(keys=["ctrl", "shift", "s"])

    assert result["keys"] == ["ctrl", "shift", "s"]
    assert keyboard.calls == [("hotkey", ("ctrl", "shift", "s"))]


def test_scroll_uses_keyboard_api(monkeypatch):
    class _Keyboard:
        def __init__(self):
            self.calls: list[int] = []

        def scroll(self, amount):
            self.calls.append(amount)

    keyboard = _Keyboard()
    monkeypatch.setattr(windows, "_keyboard_api", lambda: keyboard)

    result = windows.scroll(amount=-300)

    assert result["amount"] == -300
    assert keyboard.calls == [-300]
