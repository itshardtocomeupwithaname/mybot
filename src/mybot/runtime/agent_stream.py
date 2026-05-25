"""Streaming request helpers for the runtime agent."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from rich.console import Console

from mybot.app.config import Settings
from mybot.llm.adapter import ContextLimitError, LLMClient, LLMResponse, LLMStream, TextBlock
from mybot.llm.model_ref import model_ref_from_settings
from mybot.runtime.agent_context import (
    _prepare_request_context,
    _truncate_all_tool_results,
    build_api_messages,
)
from mybot.sessions import Session

log = logging.getLogger(__name__)

_ASSISTANT_LINE_PREFIX = "[bold bright_magenta]Assistant[/] [dim]›:[/] "


def _consume_assistant_stream(
    stream: LLMStream,
    *,
    stream_output: bool,
    console: Console | None,
    thinking_holder: list,
) -> LLMResponse:
    text_parts: list[str] = []
    try:
        if stream_output:
            prefix_sent = False
            for text in stream.text_stream:
                text_parts.append(text)
                t = thinking_holder[0]
                if t is not None and text.strip():
                    t.stop()
                    thinking_holder[0] = None
                if console is not None:
                    if not prefix_sent:
                        console.print(
                            _ASSISTANT_LINE_PREFIX,
                            end="",
                            highlight=False,
                        )
                        sys.stdout.flush()
                        prefix_sent = True
                    console.print(text, end="", highlight=False, soft_wrap=True)
                    sys.stdout.flush()
                else:
                    if not prefix_sent:
                        print("Assistant ›: ", end="", flush=True)
                        prefix_sent = True
                    print(text, end="", flush=True)
        else:
            for text in stream.text_stream:
                text_parts.append(text)
        return stream.get_final_response()
    except KeyboardInterrupt:
        stream.cleanup()
        if console is not None and stream_output:
            console.print("\n[dim]⏹ Interrupted[/]\n")
        elif stream_output:
            print("\n⏹ Interrupted\n")
        combined = "".join(text_parts)
        if combined:
            return LLMResponse(
                content=[TextBlock(text=combined)],
                stop_reason="end_turn",
            )
        return LLMResponse(content=[], stop_reason="end_turn")
    finally:
        t = thinking_holder[0]
        if t is not None:
            t.stop()
            thinking_holder[0] = None


def _handle_stream_request(
    *,
    session: Session,
    settings: Settings,
    client: LLMClient,
    system: str,
    tools: list,
    history_path: Path,
    console: Console | None,
    thinking_holder: list,
) -> tuple[LLMResponse, bool]:
    """Create a streaming LLM request with ContextLimitError recovery.

    Returns (response, interrupted).
    """
    _prepare_request_context(
        session,
        settings=settings,
        client=client,
        system=system,
        tools=tools,
        history_path=history_path,
    )
    target = model_ref_from_settings(settings)
    api_messages = build_api_messages(session, target=target)

    try:
        stream = client.stream_create(
            model=settings.model_id,
            system=system,
            messages=api_messages,
            tools=tools,
            max_tokens=settings.max_tokens,
        )
        return _consume_assistant_stream(
            stream,
            stream_output=settings.stream_output,
            console=console,
            thinking_holder=thinking_holder,
        ), False
    except KeyboardInterrupt:
        if console is not None:
            console.print("[dim]⏹ Interrupted before streaming started.[/]\n")
        return LLMResponse(content=[], stop_reason="end_turn"), True
    except ContextLimitError as e:
        cap = e.reported_cap
        base = cap if cap is not None else 2000
        emergency = max(256, base - 200)
        log.warning(
            "API context window exceeded (reported cap=%s); "
            "retrying after compact with effective threshold=%s",
            cap,
            emergency,
        )
        _prepare_request_context(
            session,
            settings=settings,
            client=client,
            system=system,
            tools=tools,
            history_path=history_path,
            override_token_threshold=emergency,
        )
        api_messages = build_api_messages(session, target=target)
        try:
            stream = client.stream_create(
                model=settings.model_id,
                system=system,
                messages=api_messages,
                tools=tools,
                max_tokens=settings.max_tokens,
            )
            return _consume_assistant_stream(
                stream,
                stream_output=settings.stream_output,
                console=console,
                thinking_holder=thinking_holder,
            ), False
        except ContextLimitError:
            log.warning(
                "API context still exceeded after emergency compact; "
                "aggressively truncating large tool_results"
            )
            _truncate_all_tool_results(session.messages, max_chars=2000)
            _prepare_request_context(
                session,
                settings=settings,
                client=client,
                system=system,
                tools=tools,
                history_path=history_path,
                override_token_threshold=emergency,
            )
            api_messages = build_api_messages(session, target=target)
            stream = client.stream_create(
                model=settings.model_id,
                system=system,
                messages=api_messages,
                tools=tools,
                max_tokens=settings.max_tokens,
            )
            return _consume_assistant_stream(
                stream,
                stream_output=settings.stream_output,
                console=console,
                thinking_holder=thinking_holder,
            ), False
