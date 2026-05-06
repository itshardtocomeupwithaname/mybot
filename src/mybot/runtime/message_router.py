from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from mybot.runtime.agent import ToolEvent, agent_loop
from mybot.app.config import Settings
from mybot.app.prompt import system_prompt
from mybot.llm.adapter import LLMClient
from mybot.sessions import DEFAULT_SESSION_TITLE, Session, SessionManager, clip_session_title
from mybot.cli.slash_commands import (
    format_mcp_status,
    format_slash_help,
    format_status,
    reset_remote_session,
)
from mybot.runtime.token_tracker import TokenTracker
from mybot.runtime.tool_ui import summarize_tool_input, summarize_tool_output
from mybot.tools.definitions import ToolHandlers
from mybot.transports.base import IncomingMessage, ReplyCallback, ReplyPayload, text_reply

log = logging.getLogger(__name__)

_TOOL_EVENT_MODE_OFF = "off"
_TOOL_EVENT_MODE_FINISH = "finish"
_TOOL_EVENT_MODE_START_AND_FINISH = "start_and_finish"
_REMOTE_SLASH_COMMANDS = frozenset({"/help", "/status", "/new", "/mcp"})
_ZERO_WIDTH_CHARS = "\u200b\u200c\u200d\ufeff"


@dataclass(frozen=True)
class MessageRouteDecision:
    accepted: bool
    session_key: str | None = None
    reply_text: str | None = None


def make_session_key(incoming: IncomingMessage) -> str:
    scope = "group" if incoming.is_group else "private"
    owner = incoming.conversation_id if incoming.is_group else incoming.sender_id
    return f"{incoming.transport}:{scope}:{owner}"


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


class MessageRouter:
    def __init__(
        self,
        *,
        settings: Settings,
        client: LLMClient,
        session_manager: SessionManager,
        tool_handlers: ToolHandlers,
        tools: list[dict],
        mcp_tools: list[dict] | None = None,
        mcp_server_info: list[dict] | None = None,
        allowed_users: set[str] | None = None,
        allow_user_discovery: bool = False,
        require_at: bool = True,
        max_reply_images: int = 5,
        tool_event_mode: str = _TOOL_EVENT_MODE_START_AND_FINISH,
        tracker_factory: Callable[[], TokenTracker] | None = None,
        run_agent: Callable[..., None] = agent_loop,
    ) -> None:
        self._settings = settings
        self._client = client
        self._session_manager = session_manager
        self._tool_handlers = tool_handlers
        self._tools = tools
        self._mcp_tools = mcp_tools or []
        self._mcp_server_info = mcp_server_info or []
        self._allowed_users = allowed_users or set()
        self._allow_user_discovery = allow_user_discovery
        self._require_at = require_at
        self._max_reply_images = max(1, max_reply_images)
        self._tool_event_mode = _normalize_tool_event_mode(tool_event_mode)
        self._tracker_factory = tracker_factory
        self._run_agent = run_agent

    def inspect(self, incoming: IncomingMessage) -> MessageRouteDecision:
        text = (incoming.text or "").strip()
        if not text:
            return MessageRouteDecision(accepted=False)
        if not self._allowed_users and self._allow_user_discovery:
            log.warning(
                "remote message rejected: allowed_users empty sender_id=%s conversation_id=%s transport=%s",
                incoming.sender_id,
                incoming.conversation_id,
                incoming.transport,
            )
            return MessageRouteDecision(
                accepted=False,
                reply_text=(
                    "QQ allowed_users 未配置，已拒绝执行远程指令。\n"
                    f"sender_id/openid: {incoming.sender_id}\n"
                    "请把这个 openid 写入 config.json 的 transports.qq.allowed_users 后重启 mybot serve。"
                ),
            )
        if self._allowed_users and incoming.sender_id not in self._allowed_users:
            log.warning(
                "remote message rejected: unauthorized sender_id=%s conversation_id=%s transport=%s is_group=%s text_preview=%r",
                incoming.sender_id,
                incoming.conversation_id,
                incoming.transport,
                incoming.is_group,
                text[:120],
            )
            return MessageRouteDecision(accepted=False, reply_text="未授权访问。")
        if incoming.is_group and self._require_at and not incoming.mentioned:
            log.info(
                "remote group message ignored: missing mention sender_id=%s conversation_id=%s transport=%s text_preview=%r",
                incoming.sender_id,
                incoming.conversation_id,
                incoming.transport,
                text[:120],
            )
            return MessageRouteDecision(accepted=False)
        log.info(
            "remote message accepted: sender_id=%s conversation_id=%s transport=%s is_group=%s",
            incoming.sender_id,
            incoming.conversation_id,
            incoming.transport,
            incoming.is_group,
        )
        return MessageRouteDecision(accepted=True, session_key=make_session_key(incoming))

    def handle_message(
        self,
        incoming: IncomingMessage,
        *,
        session_key: str | None = None,
        progress_reply: ReplyCallback | None = None,
    ) -> ReplyPayload:
        text = (incoming.text or "").strip()
        if not text:
            return ReplyPayload(text="")
        key = session_key or make_session_key(incoming)
        command_reply = self.handle_immediate_command(incoming, session_key=key)
        if command_reply is not None:
            return command_reply
        session = self._session_manager.get_or_create(key)
        system = system_prompt(self._settings, mcp_tools=self._mcp_tools)
        tracker = self._tracker_factory() if self._tracker_factory is not None else None
        start_index = len(session.messages)
        tool_event_callback = _build_tool_event_callback(
            progress_reply,
            mode=self._tool_event_mode,
        )

        session.messages.append({"role": "user", "content": text})
        if len(session.messages) == 1 and session.title == DEFAULT_SESSION_TITLE:
            session.title = clip_session_title(text)

        try:
            self._run_agent(
                session,
                settings=self._settings,
                client=self._client,
                system=system,
                tool_handlers=self._tool_handlers,
                tools=self._tools,
                console=None,
                tracker=tracker,
                tool_event_callback=tool_event_callback,
            )
        except Exception:
            if session.messages and session.messages[-1] == {"role": "user", "content": text}:
                session.messages.pop()
            self._session_manager.save(session)
            raise

        self._session_manager.save(session)
        reply_text = extract_last_assistant_text(session)
        image_paths, total_images = _extract_screenshot_paths(
            session.messages[start_index:],
            workdir=self._settings.workdir,
            max_images=self._max_reply_images,
        )
        if total_images > len(image_paths):
            reply_text = (
                reply_text.rstrip()
                + f"\n\n本轮生成了 {total_images} 张截图，已发送前 {len(image_paths)} 张，其余保存在本地工作区。"
            )
        return ReplyPayload(text=reply_text, image_paths=tuple(image_paths))

    def handle_immediate_command(
        self,
        incoming: IncomingMessage,
        *,
        session_key: str | None = None,
    ) -> ReplyPayload | None:
        text = incoming.text or ""
        command = extract_remote_slash_command(text)
        if command is None:
            return None
        key = session_key or make_session_key(incoming)
        session = self._session_manager.get_or_create(key)
        log.info(
            "remote slash command parsed: command=%s sender_id=%s conversation_id=%s raw_preview=%r",
            command,
            incoming.sender_id,
            incoming.conversation_id,
            text[:120],
        )
        return self._handle_remote_command(command, key, session)

    def _handle_remote_command(
        self,
        command: str,
        key: str,
        session: Session,
    ) -> ReplyPayload | None:
        if command == "/help":
            return text_reply(format_slash_help(mode="remote"))
        if command == "/status":
            return text_reply(
                format_status(
                    mode=f"remote/{self._settings.server.get('transport', 'qq')}",
                    settings=self._settings,
                    session=session,
                    session_key=key,
                )
            )
        if command == "/mcp":
            return text_reply(
                format_mcp_status(
                    mcp_server_info=self._mcp_server_info,
                    mcp_tools=self._mcp_tools,
                )
            )
        if command == "/new":
            reset_remote_session(self._session_manager, key)
            return text_reply(f"已开启新会话。\nsession: {key}")
        return None


def extract_remote_slash_command(text: str) -> str | None:
    cleaned = _normalize_remote_command_text(text)
    if not cleaned.startswith("/"):
        return None
    token = cleaned.split(maxsplit=1)[0].lower()
    return token if token in _REMOTE_SLASH_COMMANDS else None


def _normalize_remote_command_text(text: str) -> str:
    normalized = str(text or "").replace("／", "/")
    normalized = normalized.translate({ord(ch): None for ch in _ZERO_WIDTH_CHARS})
    return normalized.strip()


def _extract_screenshot_paths(messages: list[dict], *, workdir: Path, max_images: int) -> tuple[list[str], int]:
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
            if not isinstance(payload, dict):
                continue
            if str(payload.get("kind") or "") != "desktop.screenshot":
                continue
            path = _resolve_image_path(payload, workdir)
            if path is not None:
                all_paths.append(str(path))
    return all_paths[:max_images], len(all_paths)


def _normalize_tool_event_mode(mode: str | None) -> str:
    normalized = str(mode or _TOOL_EVENT_MODE_START_AND_FINISH).strip().lower()
    if normalized in {_TOOL_EVENT_MODE_OFF, "none", "false", "0"}:
        return _TOOL_EVENT_MODE_OFF
    if normalized in {_TOOL_EVENT_MODE_FINISH, "finish_only"}:
        return _TOOL_EVENT_MODE_FINISH
    return _TOOL_EVENT_MODE_START_AND_FINISH


def _build_tool_event_callback(
    progress_reply: ReplyCallback | None,
    *,
    mode: str,
) -> Callable[[ToolEvent], None] | None:
    if progress_reply is None or mode == _TOOL_EVENT_MODE_OFF:
        return None

    def _callback(event: ToolEvent) -> None:
        if mode == _TOOL_EVENT_MODE_FINISH and event.phase != "finish":
            return
        text = format_tool_event(event)
        if text:
            progress_reply(text_reply(text))

    return _callback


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


def _parse_tool_result_payload(content: object) -> dict | None:
    if not isinstance(content, str):
        return None
    try:
        payload = json.loads(content)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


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
