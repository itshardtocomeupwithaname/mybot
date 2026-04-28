from __future__ import annotations

import json
import platform
from pathlib import Path

from mybot.tools.desktop import windows


def run_open_app(
    workdir: Path,
    *,
    app: str | None = None,
    path: str | None = None,
    args: list[str] | None = None,
) -> str:
    return _run_windows_tool(lambda: windows.open_app(app=app, path=path, args=args or []))


def run_open_url(workdir: Path, *, url: str) -> str:
    return _run_windows_tool(lambda: windows.open_url(url=url))


def run_screenshot(
    workdir: Path,
    *,
    target: str = "screen",
    window_id: str | None = None,
) -> str:
    return _run_windows_tool(lambda: windows.screenshot(workdir=workdir, target=target, window_id=window_id))


def run_list_windows(workdir: Path, *, title_contains: str | None = None) -> str:
    return _run_windows_tool(lambda: windows.list_windows(title_contains=title_contains))


def run_focus_window(
    workdir: Path,
    *,
    window_id: str | None = None,
    title_contains: str | None = None,
) -> str:
    return _run_windows_tool(
        lambda: windows.focus_window(window_id=window_id, title_contains=title_contains)
    )


def run_type_text(workdir: Path, *, text: str, interval_ms: int = 0) -> str:
    return _run_windows_tool(lambda: windows.type_text(text=text, interval_ms=interval_ms))


def _run_windows_tool(action) -> str:
    if platform.system() != "Windows":
        return "Error: desktop tools are currently implemented only on Windows"
    try:
        result = action()
    except Exception as exc:
        return f"Error: {exc}"
    return json.dumps(result, ensure_ascii=False)
