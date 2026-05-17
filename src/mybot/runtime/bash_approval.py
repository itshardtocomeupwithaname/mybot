from __future__ import annotations

import json
from typing import Any


PENDING_BASH_APPROVAL_KEY = "pending_bash_approval"
_APPROVE_WORDS = frozenset({"批准", "同意", "允许", "yes", "approve"})
_REJECT_WORDS = frozenset({"拒绝", "取消", "不同意", "no", "reject"})


def parse_bash_tool_payload(content: object) -> dict[str, Any] | None:
    if not isinstance(content, str):
        return None
    try:
        payload = json.loads(content)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    kind = str(payload.get("kind") or "")
    if kind not in {"bash.authorization_required", "bash.blocked"}:
        return None
    return payload


def is_approval_reply(text: str) -> bool:
    return _normalize_reply(text) in _APPROVE_WORDS


def is_rejection_reply(text: str) -> bool:
    return _normalize_reply(text) in _REJECT_WORDS


def format_approval_request_text(payload: dict[str, Any]) -> str:
    command = str(payload.get("command") or "")
    categories = ", ".join(str(x) for x in payload.get("categories") or []) or "unknown"
    reasons = "; ".join(str(x) for x in payload.get("reasons") or []) or "high-risk command"
    return (
        "该命令需要你的授权后才能执行：\n\n"
        f"command: {command}\n"
        f"risk: {categories}\n"
        f"reason: {reasons}\n\n"
        "回复“批准”继续执行，回复“拒绝”取消。"
    )


def format_blocked_text(payload: dict[str, Any]) -> str:
    command = str(payload.get("command") or "")
    reasons = "; ".join(str(x) for x in payload.get("reasons") or []) or "irreversible system-level command"
    return (
        "已拒绝执行该命令。\n\n"
        f"command: {command}\n"
        f"reason: {reasons}\n\n"
        "当前策略默认拒绝不可逆的磁盘或设备级操作。"
    )


def pending_approval_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "command": str(payload.get("command") or ""),
        "background": bool(payload.get("background", False)),
        "name": payload.get("name"),
        "categories": list(payload.get("categories") or []),
        "reasons": list(payload.get("reasons") or []),
        "created_at": payload.get("created_at"),
        "tool_use_id": str(payload.get("tool_use_id") or ""),
        "request_summary": str(payload.get("request_summary") or ""),
    }


def format_pending_approval_reminder(payload: dict[str, Any]) -> str:
    command = str(payload.get("command") or "")
    return (
        "当前有待审批的 bash 命令。\n\n"
        f"command: {command}\n\n"
        "请回复“批准”继续执行，或回复“拒绝”取消。"
    )


def build_approval_continuation_text(payload: dict[str, Any], output: str) -> str:
    command = str(payload.get("command") or "")
    categories = ", ".join(str(x) for x in payload.get("categories") or []) or "unknown"
    output_text = str(output or "").strip() or "(no output)"
    return (
        "The user approved the pending bash command and it has now been executed. "
        "Continue the original task from this result. "
        "If the command appears successful, summarize the outcome clearly for the user. "
        "If additional verification is needed, do it now.\n\n"
        f"command: {command}\n"
        f"risk: {categories}\n"
        f"output:\n{output_text}"
    )


def _normalize_reply(text: str) -> str:
    return " ".join(str(text or "").strip().lower().split())
