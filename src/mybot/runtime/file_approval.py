from __future__ import annotations

import json
from typing import Any

from mybot.runtime.bash_approval import is_approval_reply, is_rejection_reply


PENDING_FILE_READ_APPROVAL_KEY = "pending_file_read_approval"


def parse_file_read_tool_payload(content: object) -> dict[str, Any] | None:
    if not isinstance(content, str):
        return None
    try:
        payload = json.loads(content)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    if str(payload.get("kind") or "") != "file_read.authorization_required":
        return None
    return payload


def format_approval_request_text(payload: dict[str, Any]) -> str:
    path = str(payload.get("path") or "")
    workdir = str(payload.get("workdir") or "")
    return (
        "该文件在当前工作区之外，需要你的授权后才能读取：\n\n"
        f"path: {path}\n"
        f"workspace: {workdir}\n\n"
        "回复“批准”继续读取，回复“拒绝”取消。"
    )


def pending_approval_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "path": str(payload.get("path") or ""),
        "workdir": str(payload.get("workdir") or ""),
        "limit": payload.get("limit"),
        "offset": int(payload.get("offset") or 1),
        "show_line_numbers": bool(payload.get("show_line_numbers", True)),
        "tool_use_id": str(payload.get("tool_use_id") or ""),
    }


def format_pending_approval_reminder(payload: dict[str, Any]) -> str:
    path = str(payload.get("path") or "")
    return (
        "当前有待审批的文件读取请求。\n\n"
        f"path: {path}\n\n"
        "请回复“批准”继续读取，或回复“拒绝”取消。"
    )


def build_approval_continuation_text(payload: dict[str, Any], output: str) -> str:
    path = str(payload.get("path") or "")
    output_text = str(output or "").strip() or "(no output)"
    return (
        "The user approved the pending outside-workspace file read and it has now completed. "
        "Continue the original task from this result. If the file content answers the previous question, "
        "use it directly; otherwise continue with the next necessary step.\n\n"
        f"path: {path}\n"
        f"output:\n{output_text}"
    )
