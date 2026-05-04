"""Agent loop: compression layers + LLM + tool execution."""
# Agent 循环主流程：压缩层 + LLM + 工具调用

from __future__ import annotations

import logging
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from rich.console import Console

from mybot.compaction.auto import consolidate_session
from mybot.compaction.estimate import count_input_tokens
from mybot.compaction.micro import micro_compact
from mybot.config import Settings
from mybot.llm.adapter import ContextLimitError, LLMClient, LLMResponse, LLMStream, TextBlock
from mybot.logging_setup import log_tool_event
from mybot.session import METADATA_CONSOLIDATED_PREFIX, Session, safe_session_filename
from mybot.token_tracker import TokenTracker
from mybot.tool_ui import render_tool_finish, render_tool_start
from mybot.tools.definitions import ToolHandlers

log = logging.getLogger(__name__)

_BASE64_PATTERN = re.compile(r"data:image/[a-zA-Z+]+;base64,[A-Za-z0-9+/=]{100,}")


@dataclass(frozen=True)
class ToolEvent:
    phase: str
    tool_name: str
    tool_input: dict[str, Any]
    status: str | None = None
    duration_ms: int | None = None
    output: str | None = None
    error_message: str | None = None


ToolEventCallback = Callable[[ToolEvent], None]


def _emit_tool_event(callback: ToolEventCallback | None, event: ToolEvent) -> None:
    if callback is None:
        return
    try:
        callback(event)
    except Exception as exc:
        log.warning("tool event callback failed: %s", exc, exc_info=True)


def _truncate_tool_result(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    cleaned = _BASE64_PATTERN.sub("[image data removed]", text)
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[:max_chars] + f"\n...[truncated, original {len(text)} chars]"


def _truncate_all_tool_results(messages: list, *, max_chars: int = 2000) -> None:
    for msg in messages:
        if msg["role"] == "user" and isinstance(msg.get("content"), list):
            for part in msg["content"]:
                if isinstance(part, dict) and part.get("type") == "tool_result":
                    text = part.get("content")
                    if isinstance(text, str) and len(text) > max_chars:
                        part["content"] = _truncate_tool_result(text, max_chars)
                    elif isinstance(text, list):
                        part["content"] = "[output replaced: too large]"

# Match REPL user line style: bold label + dim chevron (see cli Prompt.ask)
_ASSISTANT_LINE_PREFIX = "[bold bright_magenta]Assistant[/] [dim]›:[/] "


def _history_path_for_session(settings: Settings, session: Session) -> Path:
    """
    获取指定会话的 Markdown 历史文件绝对路径。
    参数:
        settings: 配置设置
        session: 会话对象
    返回:
        历史文件绝对路径
    """
    # 获取指定会话的 Markdown 历史文件绝对路径
    return (settings.workdir / "history" / f"{safe_session_filename(session.key)}.md").resolve()


def build_api_messages(session: Session) -> list:
    """
    构建传递给 Anthropic API 的消息结构：可选的滚动摘要 + 原始尾部。
    参数:
        session: 会话对象
    返回:
        传递给 Anthropic API 的消息列表
    """
    # 构建传递给 Anthropic API 的消息结构：
    # 如果历史已经被压缩（即 last_consolidated > 0），则前置汇总摘要和过渡语，再接原始窗口
    tail = session.messages[session.last_consolidated :]  # 未被摘要的新对话尾部
    prefix = session.metadata.get(METADATA_CONSOLIDATED_PREFIX)  # 查找会话元数据中的摘要内容
    if session.last_consolidated > 0 and prefix and str(prefix).strip():
        # 如果有摘要内容，首先添加摘要作为 user 消息，接着加一条 assistant 过渡语，然后拼接最近内容
        bridge = (
            "Understood. The messages after this are the recent conversation, "
            "preserved verbatim."
        )
        return [
            {"role": "user", "content": str(prefix)},
            {"role": "assistant", "content": bridge},
            *list(tail),
        ]
    # 如果还没有摘要，直接返回未被摘要的全部消息
    return list(tail)


def _ensure_context_under_threshold(
    session: Session,
    *,
    settings: Settings,
    client: LLMClient,
    system: str,
    tools: list,
    history_path: Path,
    override_token_threshold: int | None = None,
) -> None:
    threshold = (
        override_token_threshold
        if override_token_threshold is not None
        else settings.token_threshold
    )
    min_k = settings.consolidate_min_tail_messages        # 最小窗口保留消息数
    max_steps = settings.consolidate_max_rounds           # 最大归并尝试次数
    cur_k = max(min_k, settings.summarize_tail_messages)  # 当前窗口保留消息数（尝试归并时动态调整）
    last_tokens = 0                                       # 上次统计的 token 数
    steps = 0                                             # 当前尝试归并的轮数

    while steps < max_steps:  # 限定最大步数
        # 1. 构建当前用于 API 的消息窗口
        api_messages = build_api_messages(session)
        # 2. 统计 token 数
        last_tokens = count_input_tokens(
            client,
            model_id=settings.model_id,
            system=system,
            messages=api_messages,
            tools=tools,
        )
        # 3. 已低于阈值，无需再归并
        if last_tokens <= threshold:
            return

        window = session.messages[session.last_consolidated :]  # 当前激活窗口（未归并历史的消息）
        n = len(window)
        if n == 0:
            log.warning("ensure_context_under_threshold: empty active window")
            return

        log.info(
            "context over threshold (input_tokens=%s > %s), tail target k=%s",
            last_tokens,
            threshold,
            cur_k,
        )

        # 4. cur_k 不能大于或等于实际窗口长度，否则尝试减小 tail 大小
        if cur_k >= n:
            if n <= min_k:
                
                log.warning(
                    "cannot consolidate: window n=%s <= consolidate_min_tail_messages=%s",
                    n,
                    min_k,
                )
                return
            new_k = min(n - 1, max(min_k, cur_k // 2))  # 保证 new_k >= min_k，小于当前 n
            cur_k = new_k
            steps += 1
            continue

        # 5. 调用归并（摘要）函数，尝试把当前窗口部分历史转为摘要
        did = consolidate_session(
            session,
            client=client,
            model_id=settings.model_id,
            history_path=history_path,
            max_chars=settings.summarize_max_chars,
            tail_messages=cur_k,
            prefix_max_chars=settings.consolidated_prefix_max_chars,
        )
        steps += 1
        if not did:
            # 归并失败时，缩小目标窗口继续
            log.warning("consolidate_session returned False; halving tail target k")
            cur_k = max(min_k, cur_k // 2)
            continue

        # 6. 归并后再次统计 token，若仍超限继续缩小窗口
        api_messages = build_api_messages(session)
        last_tokens = count_input_tokens(
            client,
            model_id=settings.model_id,
            system=system,
            messages=api_messages,
            tools=tools,
        )
        if last_tokens <= threshold:
            return
        cur_k = max(min_k, cur_k // 2)

    # 归并尝试上限仍未达标，警告
    if last_tokens > threshold:
        log.warning(
            "ensure_context_under_threshold: exhausted consolidate_max_rounds=%s "
            "(input_tokens=%s > %s)",
            max_steps,
            last_tokens,
            threshold,
        )


def _prepare_request_context(
    session: Session,
    *,
    settings: Settings,
    client: LLMClient,
    system: str,
    tools: list,
    history_path: Path,
    override_token_threshold: int | None = None,
) -> None:
    tail_window = session.messages[session.last_consolidated :]
    micro_compact(
        tail_window,
        keep_recent=settings.keep_recent,
        min_replace_len=settings.min_replace_len,
        max_content_chars=settings.tool_result_max_chars,
    )
    _ensure_context_under_threshold(
        session,
        settings=settings,
        client=client,
        system=system,
        tools=tools,
        history_path=history_path,
        override_token_threshold=override_token_threshold,
    )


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
                    console.print(
                        text, end="", highlight=False, soft_wrap=True
                    )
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


def _response_text(response: LLMResponse) -> str:
    parts: list[str] = []
    for block in response.content:
        if getattr(block, "type", None) == "text":
            parts.append(getattr(block, "text", ""))
    return "".join(parts)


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


        _prepare_request_context(
            session,
            settings=settings,
            client=client,
            system=system,
            tools=tools,
            history_path=history_path,
        )
        api_messages = build_api_messages(session)

        try:
            try:
                stream = client.stream_create(
                    model=settings.model_id,
                    system=system,
                    messages=api_messages,
                    tools=tools,
                    max_tokens=65536,
                )
                response = _consume_assistant_stream(
                    stream,
                    stream_output=settings.stream_output,
                    console=console,
                    thinking_holder=thinking_holder,
                )
            except KeyboardInterrupt:
                interrupted = True
                if console is not None:
                    console.print("[dim]⏹ Interrupted before streaming started.[/]\n")
                response = LLMResponse(content=[], stop_reason="end_turn")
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
                api_messages = build_api_messages(session)
                try:
                    stream = client.stream_create(
                        model=settings.model_id,
                        system=system,
                        messages=api_messages,
                        tools=tools,
                        max_tokens=65536,
                    )
                    response = _consume_assistant_stream(
                        stream,
                        stream_output=settings.stream_output,
                        console=console,
                        thinking_holder=thinking_holder,
                    )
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
                    api_messages = build_api_messages(session)
                    stream = client.stream_create(
                        model=settings.model_id,
                        system=system,
                        messages=api_messages,
                        tools=tools,
                        max_tokens=65536,
                    )
                    response = _consume_assistant_stream(
                        stream,
                        stream_output=settings.stream_output,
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
        if response.content:
            messages.append({"role": "assistant", "content": [b.to_dict() for b in response.content]})
        elif not interrupted:
            log.warning("Skipping empty assistant response in session history")

        if response.stop_reason != "tool_use":
            return

        streamed_text = _response_text(response)
        if settings.stream_output and streamed_text and not streamed_text.endswith(("\n", "\r")):
            if console is not None:
                console.print()
            else:
                print()

        results: list = []
        manual_compact = False
        for block in response.content:
            if block.type == "tool_use":
                tool_input = dict(block.input)
                try:
                    render_tool_start(console, block.name, tool_input)
                except Exception as e:
                    log.warning("tool start render failed: %s", e)
                _emit_tool_event(
                    tool_event_callback,
                    ToolEvent(
                        phase="start",
                        tool_name=block.name,
                        tool_input=tool_input,
                    ),
                )
                if block.name == "compact":
                    manual_compact = True
                    output = "Compressing..."
                    status = "success"
                    error_message = None
                    duration_ms = 0
                else:
                    handler = tool_handlers.get(block.name)
                    started_at = time.perf_counter()
                    try:
                        if handler:
                            output = handler(**block.input)
                            if str(output).startswith("Error:"):
                                status = "error"
                                error_message = str(output)
                            else:
                                status = "success"
                                error_message = None
                        else:
                            output = f"Unknown tool: {block.name}"
                            status = "error"
                            error_message = output
                    except Exception as e:
                        output = f"Error: {e}"
                        status = "error"
                        error_message = str(e)
                    duration_ms = int((time.perf_counter() - started_at) * 1000)
                try:
                    render_tool_finish(
                        console,
                        block.name,
                        tool_input,
                        status,
                        duration_ms,
                        str(output),
                        error_message,
                    )
                except Exception as e:
                    log.warning("tool finish render failed: %s", e)
                _emit_tool_event(
                    tool_event_callback,
                    ToolEvent(
                        phase="finish",
                        tool_name=block.name,
                        tool_input=tool_input,
                        status=status,
                        duration_ms=duration_ms,
                        output=str(output),
                        error_message=error_message,
                    ),
                )
                log_tool_event(
                    logger=log,
                    session_key=session.key,
                    agent_scope="main",
                    tool_name=block.name,
                    tool_use_id=block.id,
                    tool_input=block.input,
                    status=status,
                    duration_ms=duration_ms,
                    result=output,
                    error_message=error_message,
                )
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": _truncate_tool_result(
                            str(output), settings.tool_result_max_chars
                        ),
                    }
                )

        messages.append({"role": "user", "content": results})

        if manual_compact:
            log.info("manual compact → adaptive consolidate")
            _ensure_context_under_threshold(
                session,
                settings=settings,
                client=client,
                system=system,
                tools=tools,
                history_path=history_path,
            )
