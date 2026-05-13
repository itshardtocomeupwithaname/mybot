"""Immediate remote slash-command parsing and handling."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from mybot.app.agents_init import format_analysis_notice, upsert_agents_file_with_analysis
from mybot.app.config import load_and_sync_config_keys, load_settings, save_config_dict
from mybot.llm.adapter import LLMClient
from mybot.app.config import Settings
from mybot.cli.slash_commands import (
    format_mcp_status,
    format_slash_help,
    format_status,
    reset_remote_session,
)
from mybot.sessions import Session, SessionManager
from mybot.transports.base import ReplyPayload, text_reply

log = logging.getLogger(__name__)

REMOTE_SLASH_COMMANDS = frozenset({"/help", "/status", "/new", "/mcp", "/init", "/model"})
ZERO_WIDTH_CHARS = "\u200b\u200c\u200d\ufeff"


@dataclass(frozen=True)
class RemoteModelCommandResult:
    reply: ReplyPayload
    settings: Settings | None = None


def normalize_remote_command_text(text: str) -> str:
    normalized = str(text or "").replace("／", "/")
    normalized = normalized.translate({ord(ch): None for ch in ZERO_WIDTH_CHARS})
    return normalized.strip()


def extract_remote_slash_command(text: str) -> str | None:
    cleaned = normalize_remote_command_text(text)
    if not cleaned.startswith("/"):
        return None
    token = cleaned.split(maxsplit=1)[0].lower()
    return token if token in REMOTE_SLASH_COMMANDS else None


def format_remote_model_profiles(data: dict) -> str:
    active = str(data.get("active_model") or "").strip()
    models = data.get("models") if isinstance(data.get("models"), dict) else {}
    lines = ["模型档案"]
    if not models:
        lines.append("尚未配置任何模型档案。")
        return "\n".join(lines)
    for i, (name, profile) in enumerate(models.items(), start=1):
        row = profile if isinstance(profile, dict) else {}
        marker = "*" if name == active else " "
        api_type = str(row.get("api_type") or "")
        model_id = str(row.get("model_id") or "")
        base_url = str(row.get("base_url") or "")
        suffix = f" base_url={base_url}" if base_url else ""
        lines.append(f"{i}. [{marker}] {name} ({api_type} / {model_id}){suffix}")
    lines.extend([
        "",
        "用法：",
        "/model list      查看列表",
        "/model <序号>    切换模型档案",
        "/model <名称>    切换模型档案",
    ])
    return "\n".join(lines)


def handle_remote_model_command(text: str, *, config_path: Path) -> RemoteModelCommandResult:
    cleaned = normalize_remote_command_text(text)
    parts = cleaned.split(maxsplit=1)
    action = parts[1].strip() if len(parts) >= 2 else ""
    data = load_and_sync_config_keys(config_path)
    models = data.get("models") if isinstance(data.get("models"), dict) else {}

    if action.lower() in ("", "list"):
        return RemoteModelCommandResult(text_reply(format_remote_model_profiles(data)))
    if action.lower() == "add":
        return RemoteModelCommandResult(text_reply("远程端不支持交互式添加模型档案。请在本机运行 mybot init 或编辑 config.json。"))
    if not models:
        return RemoteModelCommandResult(text_reply("尚未配置任何模型档案。"))

    names = list(models.keys())
    if action.isdigit():
        index = int(action)
        if index < 1 or index > len(names):
            return RemoteModelCommandResult(text_reply(f"序号超出范围：1-{len(names)}"))
        name = names[index - 1]
    else:
        name = action
        if name not in models:
            return RemoteModelCommandResult(text_reply(f"模型档案不存在：{name}\n发送 /model 查看可用档案。"))

    if str(data.get("active_model") or "").strip() == name:
        return RemoteModelCommandResult(text_reply(f"已在该模型档案：{name}"))

    data["active_model"] = name
    save_config_dict(config_path, data)
    new_settings = load_settings(config_path)
    return RemoteModelCommandResult(
        text_reply(
            f"当前模型：{new_settings.active_model}\n"
            f"api_type: {new_settings.api_type}\n"
            f"model: {new_settings.model_id}"
        ),
        settings=new_settings,
    )


def handle_remote_command(
    command: str,
    *,
    text: str | None = None,
    config_path: Path | None = None,
    key: str,
    session: Session,
    settings: Settings,
    session_manager: SessionManager,
    mcp_server_info: list[dict] | None = None,
    mcp_tools: list[dict] | None = None,
    client: LLMClient | None = None,
    tool_handlers: dict[str, object] | None = None,
    tools: list[dict[str, object]] | None = None,
) -> ReplyPayload | RemoteModelCommandResult | None:
    if command == "/help":
        return text_reply(format_slash_help(mode="remote"))
    if command == "/status":
        return text_reply(
            format_status(
                mode=f"remote/{settings.server.get('transport', 'qq')}",
                settings=settings,
                session=session,
                session_key=key,
            )
        )
    if command == "/mcp":
        return text_reply(
            format_mcp_status(
                mcp_server_info=mcp_server_info or [],
                mcp_tools=mcp_tools or [],
            )
        )
    if command == "/model":
        if config_path is None:
            return text_reply("无法处理 /model：缺少 config_path。")
        return handle_remote_model_command(text or command, config_path=config_path)
    if command == "/new":
        reset_remote_session(session_manager, key)
        return text_reply(f"已开启新会话。\nsession: {key}")
    if command == "/init":
        result = upsert_agents_file_with_analysis(
            settings.workdir,
            settings=settings,
            client=client,
            tool_handlers=tool_handlers,
            tools=tools,
        )
        notice = format_analysis_notice(result.analysis_status, result.analysis_reason)
        suffix = f"\n{notice}" if notice and result.action in {"created", "refreshed"} else ""
        if result.action == "created":
            return text_reply(f"已创建 AGENTS.md\npath: {result.path}{suffix}")
        if result.action == "refreshed":
            return text_reply(f"已刷新 AGENTS.md\npath: {result.path}{suffix}")
        if result.reason == "missing_markers":
            return text_reply("现有 AGENTS.md 缺少 AUTO 区块标记，无法安全刷新。")
        return text_reply(f"无法初始化 AGENTS.md\npath: {result.path}")
    return None
