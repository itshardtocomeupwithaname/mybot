"""Agent loop orchestration layer.

Most helper logic now lives in:
- ``agent_context.py`` for context preparation / compaction
- ``agent_stream.py`` for streaming request handling
- ``agent_tools.py`` for tool execution and event emission
"""

from __future__ import annotations

import logging
import random
import time
from rich.console import Console

from mybot.app.config import Settings
from mybot.llm.adapter import LLMClient
from mybot.llm.model_ref import model_ref_from_settings
from mybot.runtime.agent_context import (
    _history_path_for_session,
    _prepare_request_context,
    build_api_messages,
)
from mybot.runtime.agent_stream import _handle_stream_request
from mybot.runtime.agent_tools import ToolEvent, ToolEventCallback, _execute_tool_blocks
from mybot.runtime.token_tracker import TokenTracker
from mybot.sessions import Session
from mybot.tools.definitions import ToolHandlers

log = logging.getLogger(__name__)

_EMPTY_ASSISTANT_RETRY_LIMIT = 3
_EMPTY_RESPONSE_BASE_DELAY = 1.0
_EMPTY_RESPONSE_MAX_DELAY = 30.0


def agent_loop(
    session: Session,
    *,
    settings: Settings,
    client: LLMClient,
    system: str,
    tool_handlers: ToolHandlers,
    tools: list,
    console: Console | None = None,
    tracker: TokenTracker | None = None,
    tool_event_callback: ToolEventCallback | None = None,
    max_requests: int | None = None,
) -> None:
    messages = session.messages
    history_path = _history_path_for_session(settings, session)
    empty_response_retries = 0

    while True:
        if tracker is not None and max_requests is not None and tracker.request_count >= max_requests:
            raise RuntimeError(f"agent request limit reached ({max_requests})")
        thinking_holder: list = [None]
        interrupted = False
        if console is not None:
            thinking_holder[0] = console.status(
                "[dim]mybot is thinking...[/dim]",
                spinner="dots",
            )
            thinking_holder[0].start()

        try:
            response, interrupted = _handle_stream_request(
                session=session,
                settings=settings,
                client=client,
                system=system,
                tools=tools,
                history_path=history_path,
                console=console,
                thinking_holder=thinking_holder,
            )
        finally:
            t = thinking_holder[0]
            if t is not None:
                t.stop()
                thinking_holder[0] = None

        if tracker is not None:
            tracker.add(response.usage)
        assistant_msg = None
        assistant_msg_index: int | None = None
        if response.content:
            empty_response_retries = 0
            assistant_msg = {
                "role": "assistant",
                "content": [b.to_dict() for b in response.content],
                "model": model_ref_from_settings(settings).to_dict(),
            }
            if response.provider_metadata:
                assistant_msg["provider_metadata"] = response.provider_metadata
            assistant_msg_index = len(messages)
            messages.append(assistant_msg)
        elif not interrupted:
            if empty_response_retries < _EMPTY_ASSISTANT_RETRY_LIMIT:
                empty_response_retries += 1
                delay = min(
                    _EMPTY_RESPONSE_BASE_DELAY * (2 ** (empty_response_retries - 1)),
                    _EMPTY_RESPONSE_MAX_DELAY,
                ) + random.uniform(0, 0.5)
                log.warning(
                    "Received empty assistant response; retrying in %.1fs (%s/%s)",
                    delay,
                    empty_response_retries,
                    _EMPTY_ASSISTANT_RETRY_LIMIT,
                )
                time.sleep(delay)
                continue
            raise RuntimeError("provider returned empty assistant response")

        if response.stop_reason != "tool_use":
            return

        streamed_text = response.text()
        if settings.stream_output and streamed_text and not streamed_text.endswith(("\n", "\r")):
            if console is not None:
                console.print()
            else:
                print()

        try:
            tool_result = _execute_tool_blocks(
                response=response,
                session=session,
                settings=settings,
                client=client,
                system=system,
                tools=tools,
                tool_handlers=tool_handlers,
                history_path=history_path,
                console=console,
                tool_event_callback=tool_event_callback,
            )
        except BaseException:
            if (
                assistant_msg is not None
                and assistant_msg_index is not None
                and len(messages) == assistant_msg_index + 1
                and messages[assistant_msg_index] is assistant_msg
            ):
                messages.pop()
            raise
        if tool_result.stop_agent:
            session.messages.append(
                {
                    "role": "assistant",
                    "content": [{"type": "text", "text": tool_result.assistant_text or ""}],
                    "model": model_ref_from_settings(settings).to_dict(),
                }
            )
            return
