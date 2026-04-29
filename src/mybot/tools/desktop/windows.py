from __future__ import annotations

import re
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
    target_mode = (target or "screen").strip().lower()
    if target_mode != "screen":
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
        "target": target_mode,
        "path": rel_path,
        "abs_path": str(abs_path),
        "width": width,
        "height": height,
    }


def crop_screenshot(*, workdir: Path, path: str, x: int, y: int, width: int, height: int) -> dict:
    source_path = _resolve_image_path(workdir=workdir, path=path)
    image = _image().open(source_path)
    crop_box = _validated_crop_box(image.size, x=x, y=y, width=width, height=height)
    cropped = image.crop(crop_box)

    rel_dir = Path("artifacts") / "screenshots" / "crops"
    abs_dir = (workdir / rel_dir).resolve()
    abs_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{source_path.stem}_crop_{uuid.uuid4().hex[:6]}.png"
    abs_path = abs_dir / filename
    cropped.save(abs_path)

    return {
        "ok": True,
        "kind": "desktop.crop",
        "path": (rel_dir / filename).as_posix(),
        "abs_path": str(abs_path),
        "source_path": path,
        "x": int(x),
        "y": int(y),
        "width": int(width),
        "height": int(height),
    }


def ocr_screenshot(*, workdir: Path, path: str, min_confidence: float = 0.0) -> dict:
    source_path = _resolve_image_path(workdir=workdir, path=path)
    blocks = _normalize_ocr_blocks(_ocr_provider()(str(source_path)), min_confidence=min_confidence)
    return {
        "ok": True,
        "kind": "desktop.ocr",
        "path": path,
        "abs_path": str(source_path),
        "blocks": blocks,
    }


def locate_text(
    *,
    workdir: Path,
    path: str,
    query: str,
    match_mode: str = "contains",
    case_sensitive: bool = False,
    index: int | None = None,
    min_confidence: float = 0.0,
) -> dict:
    ocr_result = ocr_screenshot(workdir=workdir, path=path, min_confidence=min_confidence)
    matches = _match_ocr_blocks(
        ocr_result["blocks"],
        query=query,
        match_mode=match_mode,
        case_sensitive=case_sensitive,
    )
    result = {
        "ok": True,
        "kind": "desktop.locate_text",
        "path": path,
        "query": query,
        "matches": matches,
    }
    if index is not None:
        if index < 0 or index >= len(matches):
            raise RuntimeError(f"match index out of range: {index}")
        result["match"] = matches[index]
    return result


def click_text(
    *,
    workdir: Path,
    path: str,
    query: str,
    match_mode: str = "contains",
    case_sensitive: bool = False,
    index: int = 0,
    button: str = "left",
    clicks: int = 1,
    min_confidence: float = 0.0,
) -> dict:
    located = locate_text(
        workdir=workdir,
        path=path,
        query=query,
        match_mode=match_mode,
        case_sensitive=case_sensitive,
        index=index,
        min_confidence=min_confidence,
    )
    match = located.get("match")
    if not isinstance(match, dict):
        raise RuntimeError(f"text not found: {query}")
    _click_xy(match["center_x"], match["center_y"], button=button, clicks=clicks)
    return {
        "ok": True,
        "kind": "desktop.click_text",
        "path": path,
        "query": query,
        "clicked_text": match["text"],
        "x": match["center_x"],
        "y": match["center_y"],
        "button": button,
        "clicks": clicks,
    }


def click(
    *,
    x: int,
    y: int,
    button: str = "left",
    clicks: int = 1,
    relative_to: str = "screen",
    window_id: str | None = None,
) -> dict:
    rel = str(relative_to or "screen").strip().lower()
    screen_x = int(x)
    screen_y = int(y)
    result: dict = {
        "ok": True,
        "kind": "desktop.click",
        "x": int(x),
        "y": int(y),
        "button": button,
        "clicks": int(clicks),
        "relative_to": rel,
    }
    if rel == "window":
        hwnd, title = _resolve_window(window_id=window_id)
        left, top, _right, _bottom = _window_rect(hwnd)
        screen_x = left + int(x)
        screen_y = top + int(y)
        result["window_id"] = str(hwnd)
        result["title"] = title
    elif rel != "screen":
        raise RuntimeError(f"unsupported relative_to: {relative_to}")
    _click_xy(screen_x, screen_y, button=button, clicks=clicks)
    result["screen_x"] = screen_x
    result["screen_y"] = screen_y
    return result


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


def press_keys(*, keys: list[str]) -> dict:
    sequence = [str(key).strip() for key in keys if str(key).strip()]
    if not sequence:
        raise RuntimeError("press_keys requires at least one key")
    keyboard = _keyboard_api()
    keyboard.hotkey(*sequence)
    return {"ok": True, "keys": sequence}


def scroll(*, amount: int) -> dict:
    keyboard = _keyboard_api()
    keyboard.scroll(int(amount))
    return {"ok": True, "amount": int(amount)}


def _window_api():
    import win32gui
    import win32process

    return win32gui, win32process


def _image_grab():
    from PIL import ImageGrab

    return ImageGrab


def _image():
    from PIL import Image

    return Image


def _keyboard_api():
    import pyautogui

    return pyautogui


def _click_xy(x: int, y: int, *, button: str = "left", clicks: int = 1) -> None:
    if button not in {"left", "right", "middle"}:
        raise RuntimeError(f"unsupported mouse button: {button}")
    keyboard = _keyboard_api()
    keyboard.click(x=int(x), y=int(y), button=button, clicks=max(1, int(clicks)))


def _resolve_window(*, window_id: str | None) -> tuple[int, str]:
    if not window_id:
        raise RuntimeError("window_id is required when relative_to is window")
    win32gui, _win32process = _window_api()
    try:
        hwnd = int(str(window_id).strip())
    except ValueError as exc:
        raise RuntimeError(f"invalid window_id: {window_id}") from exc
    title = win32gui.GetWindowText(hwnd).strip()
    if not title:
        raise RuntimeError(f"window not found: {window_id}")
    return hwnd, title


def _window_rect(hwnd: int) -> tuple[int, int, int, int]:
    win32gui, _win32process = _window_api()
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    if right <= left or bottom <= top:
        raise RuntimeError(f"invalid window bounds: {hwnd}")
    return int(left), int(top), int(right), int(bottom)




def _clipboard_copy(text: str) -> None:
    import pyperclip

    pyperclip.copy(text)


def _process_name(pid: int) -> str:
    import psutil

    try:
        return psutil.Process(pid).name()
    except Exception:
        return ""


def _resolve_image_path(*, workdir: Path, path: str) -> Path:
    raw = str(path or "").strip()
    if not raw:
        raise RuntimeError("path is required")
    candidate = Path(raw)
    resolved = candidate.resolve() if candidate.is_absolute() else (workdir / candidate).resolve()
    workdir_resolved = workdir.resolve()
    if workdir_resolved not in resolved.parents and resolved != workdir_resolved:
        raise RuntimeError("image path must stay within the workspace")
    if not resolved.is_file():
        raise RuntimeError(f"image file not found: {raw}")
    return resolved


def _validated_crop_box(size: tuple[int, int], *, x: int, y: int, width: int, height: int) -> tuple[int, int, int, int]:
    img_width, img_height = size
    x = int(x)
    y = int(y)
    width = int(width)
    height = int(height)
    if width <= 0 or height <= 0:
        raise RuntimeError("width and height must be positive")
    if x < 0 or y < 0:
        raise RuntimeError("x and y must be non-negative")
    if x + width > img_width or y + height > img_height:
        raise RuntimeError("crop area exceeds image bounds")
    return (x, y, x + width, y + height)


def _normalize_ocr_blocks(result: object, *, min_confidence: float) -> list[dict]:
    rows: list[dict] = []
    for item in _iter_rapidocr_rows(result):
        box, text, score = item
        text_value = str(text or "").strip()
        if not text_value:
            continue
        confidence = float(score or 0.0)
        if confidence < float(min_confidence):
            continue
        xs = [int(round(point[0])) for point in box]
        ys = [int(round(point[1])) for point in box]
        x = min(xs)
        y = min(ys)
        width = max(xs) - x
        height = max(ys) - y
        rows.append(
            {
                "text": text_value,
                "confidence": confidence,
                "x": x,
                "y": y,
                "width": width,
                "height": height,
                "center_x": x + width // 2,
                "center_y": y + height // 2,
            }
        )
    rows.sort(key=lambda item: (item["y"], item["x"], item["text"]))
    return rows


def _iter_rapidocr_rows(result: object) -> list[tuple[list[list[float]], str, float]]:
    if isinstance(result, tuple) and result:
        return _iter_rapidocr_rows(result[0])
    if result is None:
        return []
    rows: list[tuple[list[list[float]], str, float]] = []
    for item in result:
        if not isinstance(item, (list, tuple)) or len(item) < 3:
            continue
        box, text, score = item[0], item[1], item[2]
        if not isinstance(box, (list, tuple)) or len(box) < 4:
            continue
        rows.append((list(box), str(text or ""), float(score or 0.0)))
    return rows


def _match_ocr_blocks(
    blocks: list[dict],
    *,
    query: str,
    match_mode: str,
    case_sensitive: bool,
) -> list[dict]:
    needle = str(query or "").strip()
    if not needle:
        raise RuntimeError("query is required")
    mode = str(match_mode or "contains").strip().lower()
    if mode not in {"exact", "contains", "regex"}:
        raise RuntimeError(f"unsupported match_mode: {match_mode}")

    flags = 0 if case_sensitive else re.IGNORECASE
    matched: list[dict] = []
    for block in blocks:
        text = str(block.get("text") or "")
        if mode == "exact":
            ok = text == needle if case_sensitive else text.casefold() == needle.casefold()
        elif mode == "contains":
            ok = needle in text if case_sensitive else needle.casefold() in text.casefold()
        else:
            ok = re.search(needle, text, flags=flags) is not None
        if ok:
            matched.append(block)
    return matched


def _ocr_provider():
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError:
        try:
            from rapidocr import RapidOCR
        except ImportError as exc:
            raise RuntimeError(
                "RapidOCR is not installed. Install `rapidocr_onnxruntime` to use desktop OCR tools."
            ) from exc
    return RapidOCR()
