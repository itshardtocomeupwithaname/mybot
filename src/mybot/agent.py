"""Agent loop: compression layers + LLM + tool execution."""
# Agent 循环主流程：压缩层 + LLM + 工具调用

from __future__ import annotations

import logging
import sys

from anthropic import Anthropic
from rich.console import Console

from mybot.compaction.auto import auto_compact
from mybot.compaction.estimate import count_input_tokens
from mybot.compaction.micro import micro_compact
from mybot.config import Settings
from mybot.tools.definitions import ToolHandlers

log = logging.getLogger(__name__)

# Match REPL user line style: bold label + dim chevron (see cli Prompt.ask)
_ASSISTANT_LINE_PREFIX = "[bold bright_magenta]Assistant[/] [dim]›:[/] "


def _consume_assistant_stream(
    stream,
    *,
    stream_output: bool,
    console: Console | None,
    thinking_holder: list,
):
    """
    单次 LLM 流（tool loop 里每进一次 ``messages.stream`` 调用一次）。

    ``thinking_holder`` 为 ``[rich.Status | None]``：已由调用方 ``start()``，本函数读 ``text_stream``；
    仅在**第一个有内容的块**（``text.strip()`` 非空）时 ``stop()`` 并置 ``holder[0]=None``；
    各块照常打印。无此类块（如仅 tool_use）则在 finally 里停 spinner。返回 ``get_final_message()``。
    """
    try:
        if stream_output:
            prefix_sent = False
            for text in stream.text_stream:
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
            for _ in stream.text_stream:
                pass
        return stream.get_final_message()
    finally:
        t = thinking_holder[0]
        if t is not None:
            t.stop()
            thinking_holder[0] = None


def agent_loop(
    messages: list,
    *,
    settings: Settings,
    client: Anthropic,
    system: str,
    tool_handlers: ToolHandlers,
    tools: list,
    console: Console | None = None,
) -> None:
    # 外层一轮 = 可能多段：每段先 spinner（含建连），再 API stream（收流 → 首段可见文字停 spinner → 打印）；tool 则追加 tool_result 后再进下一段
    while True:
        # 微压缩消息队列，仅保留最近若干条tool_result，较旧的且长度大于min_replace_len的进行替换为占位符
        micro_compact(
            messages,
            keep_recent=settings.keep_recent,
            min_replace_len=settings.min_replace_len,
        )

        # 官方 input_tokens 超阈值则自动压缩历史（与本次 messages.create 参数一致）
        input_tokens = count_input_tokens(
                client,
                model_id=settings.model_id,
                system=system,
                messages=messages,
                tools=tools,
            )
        # 如果输入token数量超过阈值，则自动压缩历史
        if input_tokens > settings.token_threshold:
            log.info("auto_compact triggered (input_tokens > %s)", settings.token_threshold)
            # auto_compact 返回一个新的 message 列表，用 messages[:] 原地替换本轮上下文。
            # 结构为：
            #   1) user：含老历史摘要 + transcript 路径（完整记录在 .jsonl）
            #   2) assistant：桥接说明「后面是保留的近况」
            #   3) （若配置了 summarize_tail_messages）末尾若干条原始 message 原样追加，不参与摘要
            # 若无尾部保留，则仅上述两条，相当于整段历史被压成摘要轮次。
            messages[:] = auto_compact(
                messages,
                client=client,
                model_id=settings.model_id,
                transcript_dir=settings.transcript_dir,
                max_chars=settings.summarize_max_chars,
                tail_messages=settings.summarize_tail_messages,
            )

        # 每轮 tool loop：先 spinner（含连到 API 前），再 messages.stream → 首段可见文字停 spinner
        thinking_holder: list = [None]
        if console is not None:
            thinking_holder[0] = console.status(
                "[dim]mybot is thinking...[/dim]",
                spinner="dots",
            )
            thinking_holder[0].start()
        try:
            with client.messages.stream(
                model=settings.model_id,
                system=system,
                messages=messages,
                tools=tools,
                max_tokens=8000,
            ) as stream:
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
        # 将LLM的回复追加到消息历史，目前role为assistant
        messages.append({"role": "assistant", "content": response.content})

        # 如果不是工具调用阶段，直接返回（即AI普通回复结束本轮）
        if response.stop_reason != "tool_use":
            return

        results: list = []  # 存放所有工具运行结果
        manual_compact = False  # 标志位：是否手动压缩
        for block in response.content:
            # 遍历 LLM 的回复内容，找到工具调用部分
            if block.type == "tool_use":
                # 如果工具名称为 compact，则触发手动压缩
                if block.name == "compact":
                    # 特殊名称compact，触发手动压缩
                    manual_compact = True
                    output = "Compressing..."
                else:
                    # 查找工具handler
                    handler = tool_handlers.get(block.name)
                    try:
                        output = (
                            handler(**block.input)    # 执行工具
                            if handler
                            else f"Unknown tool: {block.name}"
                        )
                    except Exception as e:
                        output = f"Error: {e}"    # 工具出错返回异常信息
                log.info("> %s: %s", block.name, str(output)[:200])
                # 汇总本block的工具运行结果
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": str(output),
                    }
                )

        # 将工具执行结果作为user消息，加入历史给AI继续推理
        messages.append({"role": "user", "content": results})

        if manual_compact:
            # 手动 compact：返回值含义同上（摘要桥接 + 可选尾部原文），整体替换 messages。
            log.info("manual compact")
            messages[:] = auto_compact(
                messages,
                client=client,
                model_id=settings.model_id,
                transcript_dir=settings.transcript_dir,
                max_chars=settings.summarize_max_chars,
                tail_messages=settings.summarize_tail_messages,
            )
