"""Immediate remote slash-command parsing and handling."""

from __future__ import annotations

import logging

from mybot.app.agents_init import initialize_agents_file_with_analysis, refresh_agents_file_with_analysis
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

REMOTE_SLASH_COMMANDS = frozenset({"/help", "/status", "/new", "/mcp", "/init-agents", "/refresh-agents"})
ZERO_WIDTH_CHARS = "\u200b\u200c\u200d\ufeff"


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


def handle_remote_command(
    command: str,
    *,
    key: str,
    session: Session,
    settings: Settings,
    session_manager: SessionManager,
    mcp_server_info: list[dict] | None = None,
    mcp_tools: list[dict] | None = None,
    client: LLMClient | None = None,
    tool_handlers: dict[str, object] | None = None,
    tools: list[dict[str, object]] | None = None,
) -> ReplyPayload | None:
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
    if command == "/new":
        reset_remote_session(session_manager, key)
        return text_reply(f"已开启新会话。\nsession: {key}")
    if command == "/init-agents":
        result = initialize_agents_file_with_analysis(
            settings.workdir,
            settings=settings,
            client=client,
            tool_handlers=tool_handlers,
            tools=tools,
        )
        if result.created:
            return text_reply(f"已创建 AGENTS.md\npath: {result.path}")
        return text_reply(f"AGENTS.md 已存在\npath: {result.path}")
    if command == "/refresh-agents":
        result = refresh_agents_file_with_analysis(
            settings.workdir,
            settings=settings,
            client=client,
            tool_handlers=tool_handlers,
            tools=tools,
        )
        if result.updated:
            return text_reply(f"已刷新 AGENTS.md\npath: {result.path}")
        if result.reason == "missing":
            return text_reply("当前工作区还没有 AGENTS.md，请先执行 /init-agents")
        if result.reason == "missing_markers":
            return text_reply("现有 AGENTS.md 缺少 AUTO 区块标记，无法安全刷新。")
        return text_reply(f"无法刷新 AGENTS.md\npath: {result.path}")
    return None
