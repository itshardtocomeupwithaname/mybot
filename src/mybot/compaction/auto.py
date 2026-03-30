"""Layer 2/3: save transcript, summarize older turns, optionally keep recent messages verbatim."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from anthropic import Anthropic

log = logging.getLogger(__name__)


def _split_head_tail(messages: list, tail_n: int) -> tuple[list, list]:
    """
    将 messages 分为待摘要的 head 与保留原文的 tail。
    tail 目标条数为 tail_n；若 tail 首条不是 user，则从 head 并入更早的消息直到 tail 以 user 开头
    （避免摘要后出现连续 assistant，违反多轮约定）。
    """
    if tail_n <= 0 or len(messages) <= tail_n:
        return list(messages), []

    head = list(messages[:-tail_n]) # 截取 head 部分，不包括 tail_n 条消息
    tail = list(messages[-tail_n:]) # 截取 tail 部分，包括 tail_n 条消息
    while tail and head and tail[0].get("role") != "user":
        # 如果 tail 的首条消息不是 user，则将 head 的最后一条消息插入到 tail 的开头
        tail.insert(0, head.pop())
    if not head:
        return list(messages), []
    return head, tail


def auto_compact(
    messages: list,
    *,
    client: Anthropic,
    model_id: str,
    transcript_dir: Path,
    max_chars: int,
    tail_messages: int = 0,
) -> list:
    transcript_dir.mkdir(parents=True, exist_ok=True)
    transcript_path = transcript_dir / f"transcript_{int(time.time())}.jsonl"

    with open(transcript_path, "w", encoding="utf-8") as f:
        for msg in messages:
            f.write(json.dumps(msg, default=str, ensure_ascii=False) + "\n")
    log.info("Transcript saved: %s", transcript_path)

    head, tail = _split_head_tail(messages, tail_messages)
    if not tail:
        # 与旧行为一致：整段参与摘要
        head = list(messages)
    else:
        log.info(
            "auto_compact: summarizing %s older messages, keeping %s recent verbatim",
            len(head),
            len(tail),
        )

    # 将 head 部分序列化为文本
    blob = json.dumps(head, default=str, ensure_ascii=False)
    # 为什么是最后 max_chars 个字符？
    # 使用末尾字符：对于对话历史，尾部通常包含最近的上下文、最新的问题线索，以及与当前状态最相关的步骤或决策。
    # 保留末尾部分有助于保证后续摘要对最近上下文具备最大连续性，而不会只描述开头，忽略后续的高价值交互。
    # 否则返回整个 blob
    conversation_text = blob[-max_chars:] if len(blob) > max_chars else blob

    response = client.messages.create(
        model=model_id,
        messages=[
            {
                "role": "user",
                "content": (
                    "The following JSON is an EARLIER segment of a coding-agent conversation "
                    "(more recent turns are omitted here and preserved separately). "
                    "Summarize it for continuity. Include: "
                    "1) What was accomplished, 2) State leading up to the omitted recent turns, "
                    "3) Key decisions and constraints. "
                    "Be concise but preserve critical details.\n\n"
                    + conversation_text
                ),
            }
        ],
        max_tokens=2000,
    )
    summary = response.content[0].text

    prefix = (
        f"[Older conversation summarized. Full transcript: {transcript_path}]\n\n{summary}"
    )
    bridge = [
        {"role": "user", "content": prefix},
        {
            "role": "assistant",
            "content": (
                "Understood. The messages after this are the recent conversation, preserved verbatim."
            ),
        },
    ]
    if tail:
        return bridge + tail # 将 bridge 和 tail 合并，返回新的消息队列
    return bridge # 如果 tail 为空，则返回 bridge
