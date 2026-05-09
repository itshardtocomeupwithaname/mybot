"""Reply/event helpers for remote runtime messaging."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Callable

from mybot.runtime.agent_tools import ToolEvent
from mybot.runtime.tool_ui import summarize_tool_input, summarize_tool_output
from mybot.sessions import Session
from mybot.transports.base import ReplyCallback, text_reply

TOOL_EVENT_MODE_OFF = "off"
TOOL_EVENT_MODE_FINISH = "finish"
TOOL_EVENT_MODE_START_AND_FINISH = "start_and_finish"


def extract_last_assistant_text(session: Session) -> str:
    for msg in reversed(session.messages):
        if msg.get("role") != "assistant":
            continue
        content = msg.get("content")
        if isinstance(content, str):
            text = content.strip()
            if text:
                return text
            continue
        if not isinstance(content, list):
            continue
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                text = str(block.get("text") or "").strip()
                if text:
                    parts.append(text)
        if parts:
            return "\n".join(parts)
    return "已完成，但没有生成文本回复。"


def _parse_tool_result_payload(content: object) -> dict | None:
    if not isinstance(content, str):
        return None
    try:
        payload = json.loads(content)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _extract_markdown_image_path(content: object, workdir: Path) -> Path | None:
    if not isinstance(content, str):
        return None
    match = re.search(r"\[Screenshot of [^\]]+\]\(([^)]+\.png)\)", content, flags=re.IGNORECASE)
    if not match:
        return None
    raw = match.group(1).strip()
    rel = raw[2:] if raw.startswith("./") else raw
    path = (workdir / rel).resolve()
    try:
        path.relative_to(workdir.resolve())
    except ValueError:
        return None
    return path if path.is_file() else None


def _resolve_image_path(payload: dict, workdir: Path) -> Path | None:
    abs_path_raw = payload.get("abs_path")
    if isinstance(abs_path_raw, str) and abs_path_raw.strip():
        path = Path(abs_path_raw).expanduser().resolve()
        return path if path.is_file() else None

    rel_path_raw = payload.get("path")
    if isinstance(rel_path_raw, str) and rel_path_raw.strip():
        path = (workdir / rel_path_raw).resolve()
        return path if path.is_file() else None
    return None


def extract_screenshot_paths(messages: list[dict], *, workdir: Path, max_images: int) -> tuple[list[str], int]:
    all_paths: list[str] = []
    for msg in messages:
        if msg.get("role") != "user":
            continue
        content = msg.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if not isinstance(part, dict) or part.get("type") != "tool_result":
                continue
            payload = _parse_tool_result_payload(part.get("content"))
            path: Path | None = None
            if isinstance(payload, dict) and str(payload.get("kind") or "") == "desktop.screenshot":
                path = _resolve_image_path(payload, workdir)
            else:
                path = _extract_markdown_image_path(part.get("content"), workdir)
            if path is not None:
                all_paths.append(str(path))
    return all_paths[:max_images], len(all_paths)


def normalize_tool_event_mode(mode: str | None) -> str:
    normalized = str(mode or TOOL_EVENT_MODE_START_AND_FINISH).strip().lower()
    if normalized in {TOOL_EVENT_MODE_OFF, "none", "false", "0"}:
        return TOOL_EVENT_MODE_OFF
    if normalized in {TOOL_EVENT_MODE_FINISH, "finish_only"}:
        return TOOL_EVENT_MODE_FINISH
    return TOOL_EVENT_MODE_START_AND_FINISH


def format_tool_event(event: ToolEvent) -> str:
    if event.phase == "start":
        lines = [f"[tool] {event.tool_name} 正在执行"]
        args = summarize_tool_input(event.tool_input)
        if args:
            lines.append(f"args: {args}")
        return "\n".join(lines)

    if event.phase == "finish":
        success = event.status == "success"
        status_text = "执行成功" if success else "执行失败"
        duration = event.duration_ms if event.duration_ms is not None else 0
        lines = [f"[tool] {event.tool_name} {status_text} · {duration}ms"]
        preview = summarize_tool_output(
            event.tool_name,
            event.tool_input,
            event.output or "",
            event.error_message,
        )
        if preview:
            label = "result" if success else "error"
            lines.append(f"{label}: {preview}")
        return "\n".join(lines)

    return ""


def build_tool_event_callback(
    progress_reply: ReplyCallback | None,
    *,
    mode: str,
) -> Callable[[ToolEvent], None] | None:
    if progress_reply is None or mode == TOOL_EVENT_MODE_OFF:
        return None

    def _callback(event: ToolEvent) -> None:
        if mode == TOOL_EVENT_MODE_FINISH and event.phase != "finish":
            return
        text = format_tool_event(event)
        if text:
            progress_reply(text_reply(text))

    return _callback
