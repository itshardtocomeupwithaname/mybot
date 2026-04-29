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


def run_crop_screenshot(
    workdir: Path,
    *,
    path: str,
    x: int,
    y: int,
    width: int,
    height: int,
) -> str:
    return _run_windows_tool(
        lambda: windows.crop_screenshot(
            workdir=workdir,
            path=path,
            x=x,
            y=y,
            width=width,
            height=height,
        )
    )


def run_ocr_screenshot(
    workdir: Path,
    *,
    path: str,
    min_confidence: float = 0.0,
) -> str:
    return _run_windows_tool(
        lambda: windows.ocr_screenshot(
            workdir=workdir,
            path=path,
            min_confidence=min_confidence,
        )
    )


def run_locate_text(
    workdir: Path,
    *,
    path: str,
    query: str,
    match_mode: str = "contains",
    case_sensitive: bool = False,
    index: int | None = None,
    min_confidence: float = 0.0,
) -> str:
    return _run_windows_tool(
        lambda: windows.locate_text(
            workdir=workdir,
            path=path,
            query=query,
            match_mode=match_mode,
            case_sensitive=case_sensitive,
            index=index,
            min_confidence=min_confidence,
        )
    )


def run_click_text(
    workdir: Path,
    *,
    path: str,
    query: str,
    match_mode: str = "contains",
    case_sensitive: bool = False,
    index: int = 0,
    button: str = "left",
    clicks: int = 1,
    min_confidence: float = 0.0,
) -> str:
    return _run_windows_tool(
        lambda: windows.click_text(
            workdir=workdir,
            path=path,
            query=query,
            match_mode=match_mode,
            case_sensitive=case_sensitive,
            index=index,
            button=button,
            clicks=clicks,
            min_confidence=min_confidence,
        )
    )


def run_click(
    workdir: Path,
    *,
    x: int,
    y: int,
    button: str = "left",
    clicks: int = 1,
    relative_to: str = "screen",
    window_id: str | None = None,
) -> str:
    return _run_windows_tool(
        lambda: windows.click(
            x=x,
            y=y,
            button=button,
            clicks=clicks,
            relative_to=relative_to,
            window_id=window_id,
        )
    )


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


def run_press_keys(workdir: Path, *, keys: list[str]) -> str:
    return _run_windows_tool(lambda: windows.press_keys(keys=keys))


def run_scroll(workdir: Path, *, amount: int) -> str:
    return _run_windows_tool(lambda: windows.scroll(amount=amount))


def _run_windows_tool(action) -> str:
    if platform.system() != "Windows":
        return "Error: desktop tools are currently implemented only on Windows"
    try:
        result = action()
    except Exception as exc:
        return f"Error: {exc}"
    return json.dumps(result, ensure_ascii=False)
