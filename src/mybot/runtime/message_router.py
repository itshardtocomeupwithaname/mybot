from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

from mybot.llm.client import create_llm_client
from mybot.llm.model_ref import model_ref_from_settings
from mybot.runtime.agent import ToolEvent, agent_loop
from mybot.runtime.bash_approval import (
    PENDING_BASH_APPROVAL_KEY,
    build_approval_continuation_text,
    format_pending_approval_reminder,
    is_approval_reply,
    is_rejection_reply,
)
from mybot.runtime.file_approval import (
    PENDING_FILE_READ_APPROVAL_KEY,
    build_approval_continuation_text as build_file_read_approval_continuation_text,
    format_pending_approval_reminder as format_pending_file_read_approval_reminder,
)
from mybot.app.config import Settings
from mybot.app.prompt import system_prompt
from mybot.llm.adapter import LLMClient
from mybot.sessions import DEFAULT_SESSION_TITLE, Session, SessionManager, clip_session_title
from mybot.tools.definitions import build_tool_registry
from mybot.runtime.message_reply import (
    TOOL_EVENT_MODE_FINISH,
    TOOL_EVENT_MODE_OFF,
    TOOL_EVENT_MODE_START_AND_FINISH,
    build_tool_event_callback,
    extract_last_assistant_text,
    extract_screenshot_paths,
    normalize_tool_event_mode,
)
from mybot.runtime.remote_commands import (
    RemoteModelCommandResult,
    extract_remote_slash_command,
    handle_remote_command,
)
from mybot.runtime.token_tracker import TokenTracker
from mybot.tools.definitions import ToolHandlers
from mybot.transports.base import IncomingMessage, ReplyCallback, ReplyPayload

log = logging.getLogger(__name__)


def _replace_tool_result_content(session: Session, tool_use_id: str, content: str) -> bool:
    """Update an existing tool_result in session history instead of appending a duplicate."""
    if not tool_use_id:
        return False
    for message in reversed(session.messages):
        if message.get("role") != "user":
            continue
        parts = message.get("content")
        if not isinstance(parts, list):
            continue
        for part in parts:
            if not isinstance(part, dict):
                continue
            if part.get("type") != "tool_result":
                continue
            if str(part.get("tool_use_id") or "") != tool_use_id:
                continue
            part["content"] = content
            return True
    return False


@dataclass(frozen=True)
class MessageRouteDecision:
    accepted: bool
    session_key: str | None = None
    reply_text: str | None = None


def make_session_key(incoming: IncomingMessage) -> str:
    scope = "group" if incoming.is_group else "private"
    owner = incoming.conversation_id if incoming.is_group else incoming.sender_id
    return f"{incoming.transport}:{scope}:{owner}"


class MessageRouter:
    def __init__(
        self,
        *,
        settings: Settings,
        client: LLMClient,
        session_manager: SessionManager,
        tool_handlers: ToolHandlers,
        tools: list[dict],
        config_path: Path | None = None,
        mcp_manager: object | None = None,
        mcp_tools: list[dict] | None = None,
        mcp_server_info: list[dict] | None = None,
        allowed_users: set[str] | None = None,
        allow_user_discovery: bool = False,
        require_at: bool = True,
        max_reply_images: int = 5,
        tool_event_mode: str = TOOL_EVENT_MODE_START_AND_FINISH,
        tracker_factory: Callable[[], TokenTracker] | None = None,
        run_agent: Callable[..., None] = agent_loop,
    ) -> None:
        self._settings = settings
        self._client = client
        self._session_manager = session_manager
        self._tool_handlers = tool_handlers
        self._tools = tools
        self._config_path = config_path
        self._mcp_manager = mcp_manager
        self._mcp_tools = mcp_tools or []
        self._mcp_server_info = mcp_server_info or []
        self._allowed_users = allowed_users or set()
        self._allow_user_discovery = allow_user_discovery
        self._require_at = require_at
        self._max_reply_images = max(1, max_reply_images)
        self._tool_event_mode = normalize_tool_event_mode(tool_event_mode)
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
        session = self._session_manager.get_or_create(key)
        pending_reply = self._handle_pending_file_read_approval(session, text)
        if pending_reply is not None:
            self._session_manager.save(session)
            return pending_reply
        pending_reply = self._handle_pending_bash_approval(session, text)
        if pending_reply is not None:
            self._session_manager.save(session)
            return pending_reply
        command_reply = self.handle_immediate_command(incoming, session_key=key)
        if command_reply is not None:
            return command_reply
        system = system_prompt(self._settings, mcp_tools=self._mcp_tools)
        tracker = self._tracker_factory() if self._tracker_factory is not None else None
        start_index = len(session.messages)
        tool_event_callback = build_tool_event_callback(
            progress_reply,
            mode=self._tool_event_mode,
        )

        session.messages.append({"role": "user", "content": text, "model": model_ref_from_settings(self._settings).to_dict()})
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
            if session.messages and session.messages[-1].get("role") == "user" and session.messages[-1].get("content") == text:
                session.messages.pop()
            self._session_manager.save(session)
            raise

        self._session_manager.save(session)
        reply_text = extract_last_assistant_text(session)
        image_paths, total_images = extract_screenshot_paths(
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

    def _handle_pending_bash_approval(self, session: Session, text: str) -> ReplyPayload | None:
        pending = session.metadata.get(PENDING_BASH_APPROVAL_KEY)
        if not isinstance(pending, dict):
            return None
        if is_approval_reply(text):
            session.messages.append({"role": "user", "content": text, "model": model_ref_from_settings(self._settings).to_dict()})
            handler = self._tool_handlers.get("bash")
            if handler is None:
                session.metadata.pop(PENDING_BASH_APPROVAL_KEY, None)
                reply_text = "无法执行待审批命令：bash 工具不可用。"
                session.messages.append({"role": "assistant", "content": [{"type": "text", "text": reply_text}], "model": model_ref_from_settings(self._settings).to_dict()})
                return ReplyPayload(text=reply_text)
            output = handler(
                command=str(pending.get("command") or ""),
                background=bool(pending.get("background", False)),
                name=pending.get("name"),
                approval_override=True,
            )
            session.metadata.pop(PENDING_BASH_APPROVAL_KEY, None)
            tool_use_id = str(pending.get("tool_use_id") or "")
            if tool_use_id and not _replace_tool_result_content(session, tool_use_id, str(output)):
                log.warning(
                    "pending bash approval: tool_result not found for tool_use_id=%s; skipping duplicate append",
                    tool_use_id,
                )
            continuation_text = build_approval_continuation_text(pending, str(output))
            session.messages.append(
                {
                    "role": "user",
                    "content": continuation_text,
                    "model": model_ref_from_settings(self._settings).to_dict(),
                }
            )
            start_index = len(session.messages)
            system = system_prompt(self._settings, mcp_tools=self._mcp_tools)
            tracker = self._tracker_factory() if self._tracker_factory is not None else None
            self._run_agent(
                session,
                settings=self._settings,
                client=self._client,
                system=system,
                tool_handlers=self._tool_handlers,
                tools=self._tools,
                console=None,
                tracker=tracker,
                tool_event_callback=None,
            )
            reply_text = extract_last_assistant_text(session)
            image_paths, total_images = extract_screenshot_paths(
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
        if is_rejection_reply(text):
            session.messages.append({"role": "user", "content": text, "model": model_ref_from_settings(self._settings).to_dict()})
            session.metadata.pop(PENDING_BASH_APPROVAL_KEY, None)
            reply_text = "已取消执行该 bash 命令。"
            session.messages.append({"role": "assistant", "content": [{"type": "text", "text": reply_text}], "model": model_ref_from_settings(self._settings).to_dict()})
            return ReplyPayload(text=reply_text)
        reply_text = format_pending_approval_reminder(pending)
        session.messages.append({"role": "user", "content": text, "model": model_ref_from_settings(self._settings).to_dict()})
        session.messages.append({"role": "assistant", "content": [{"type": "text", "text": reply_text}], "model": model_ref_from_settings(self._settings).to_dict()})
        return ReplyPayload(text=reply_text)

    def _handle_pending_file_read_approval(self, session: Session, text: str) -> ReplyPayload | None:
        pending = session.metadata.get(PENDING_FILE_READ_APPROVAL_KEY)
        if not isinstance(pending, dict):
            return None
        if is_approval_reply(text):
            session.messages.append({"role": "user", "content": text, "model": model_ref_from_settings(self._settings).to_dict()})
            handler = self._tool_handlers.get("read_file")
            if handler is None:
                session.metadata.pop(PENDING_FILE_READ_APPROVAL_KEY, None)
                reply_text = "无法读取待审批文件：read_file 工具不可用。"
                session.messages.append({"role": "assistant", "content": [{"type": "text", "text": reply_text}], "model": model_ref_from_settings(self._settings).to_dict()})
                return ReplyPayload(text=reply_text)
            output = handler(
                path=str(pending.get("path") or ""),
                limit=pending.get("limit"),
                offset=int(pending.get("offset") or 1),
                show_line_numbers=bool(pending.get("show_line_numbers", True)),
                approval_override=True,
            )
            session.metadata.pop(PENDING_FILE_READ_APPROVAL_KEY, None)
            tool_use_id = str(pending.get("tool_use_id") or "")
            if tool_use_id and not _replace_tool_result_content(session, tool_use_id, str(output)):
                log.warning(
                    "pending file read approval: tool_result not found for tool_use_id=%s; skipping duplicate append",
                    tool_use_id,
                )
            continuation_text = build_file_read_approval_continuation_text(pending, str(output))
            session.messages.append(
                {
                    "role": "user",
                    "content": continuation_text,
                    "model": model_ref_from_settings(self._settings).to_dict(),
                }
            )
            start_index = len(session.messages)
            system = system_prompt(self._settings, mcp_tools=self._mcp_tools)
            tracker = self._tracker_factory() if self._tracker_factory is not None else None
            self._run_agent(
                session,
                settings=self._settings,
                client=self._client,
                system=system,
                tool_handlers=self._tool_handlers,
                tools=self._tools,
                console=None,
                tracker=tracker,
                tool_event_callback=None,
            )
            reply_text = extract_last_assistant_text(session)
            image_paths, total_images = extract_screenshot_paths(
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
        if is_rejection_reply(text):
            session.messages.append({"role": "user", "content": text, "model": model_ref_from_settings(self._settings).to_dict()})
            session.metadata.pop(PENDING_FILE_READ_APPROVAL_KEY, None)
            reply_text = "已取消读取该文件。"
            session.messages.append({"role": "assistant", "content": [{"type": "text", "text": reply_text}], "model": model_ref_from_settings(self._settings).to_dict()})
            return ReplyPayload(text=reply_text)
        reply_text = format_pending_file_read_approval_reminder(pending)
        session.messages.append({"role": "user", "content": text, "model": model_ref_from_settings(self._settings).to_dict()})
        session.messages.append({"role": "assistant", "content": [{"type": "text", "text": reply_text}], "model": model_ref_from_settings(self._settings).to_dict()})
        return ReplyPayload(text=reply_text)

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
        return self._handle_remote_command(command, text, key, session)

    def _handle_remote_command(
        self,
        command: str,
        text: str,
        key: str,
        session: Session,
    ) -> ReplyPayload | None:
        result = handle_remote_command(
            command,
            text=text,
            config_path=self._config_path,
            key=key,
            session=session,
            settings=self._settings,
            session_manager=self._session_manager,
            mcp_server_info=self._mcp_server_info,
            mcp_tools=self._mcp_tools,
            client=self._client,
            tool_handlers=self._tool_handlers,
            tools=self._tools,
        )
        if isinstance(result, RemoteModelCommandResult):
            if result.settings is not None:
                self._reload_runtime_for_settings(result.settings)
            return result.reply
        return result

    def _reload_runtime_for_settings(self, settings: Settings) -> None:
        settings = replace(settings, stream_output=self._settings.stream_output)
        client = create_llm_client(settings)
        handlers, tools = build_tool_registry(settings, client, mcp_manager=self._mcp_manager)
        self._settings = settings
        self._client = client
        self._tool_handlers = handlers
        self._tools = tools
