from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from mybot.agent import agent_loop
from mybot.config import Settings, system_prompt
from mybot.llm.adapter import LLMClient
from mybot.session import DEFAULT_SESSION_TITLE, Session, SessionManager, clip_session_title
from mybot.token_tracker import TokenTracker
from mybot.tools.definitions import ToolHandlers
from mybot.transports.base import IncomingMessage, ReplyPayload

log = logging.getLogger(__name__)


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
        allowed_users: set[str] | None = None,
        require_at: bool = True,
        max_reply_images: int = 5,
        tracker_factory: Callable[[], TokenTracker] | None = None,
        run_agent: Callable[..., None] = agent_loop,
    ) -> None:
        self._settings = settings
        self._client = client
        self._session_manager = session_manager
        self._tool_handlers = tool_handlers
        self._tools = tools
        self._mcp_tools = mcp_tools or []
        self._allowed_users = allowed_users or set()
        self._require_at = require_at
        self._max_reply_images = max(1, max_reply_images)
        self._tracker_factory = tracker_factory
        self._run_agent = run_agent

    def inspect(self, incoming: IncomingMessage) -> MessageRouteDecision:
        text = (incoming.text or "").strip()
        if not text:
            return MessageRouteDecision(accepted=False)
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
    ) -> ReplyPayload:
        text = (incoming.text or "").strip()
        if not text:
            return ReplyPayload(text="")
        key = session_key or make_session_key(incoming)
        session = self._session_manager.get_or_create(key)
        system = system_prompt(self._settings, mcp_tools=self._mcp_tools)
        tracker = self._tracker_factory() if self._tracker_factory is not None else None
        start_index = len(session.messages)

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
