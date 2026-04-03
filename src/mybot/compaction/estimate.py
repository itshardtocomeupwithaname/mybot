"""统计输入 token 数。

优先使用 Anthropic Messages Count Tokens API；若代理不支持该端点（返回 404），
回退到基于字符数的粗略估算（英文约 4 字符/token，中文约 1.5 字符/token）。
"""

from __future__ import annotations

import json
import logging

from anthropic import Anthropic

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 粗略估算：不需要调 API，适用于不支持 count_tokens 的代理
# ---------------------------------------------------------------------------

def _estimate_tokens(text: str) -> int:
    """粗略估算文本的 token 数。"""
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    latin = len(text) - cjk
    return int(cjk / 1.5 + latin / 4)


def _estimate_input_tokens(
    *,
    system: str,
    messages: list,
    tools: list,
) -> int:
    """对整次请求做本地粗略估算。"""
    total = _estimate_tokens(system)
    total += _estimate_tokens(json.dumps(tools, ensure_ascii=False))
    for msg in messages:
        content = msg.get("content", "")
        if isinstance(content, list):
            content = "".join(
                block.get("text", "") if isinstance(block, dict) else str(block)
                for block in content
            )
        total += _estimate_tokens(str(content))
    return total


# ---------------------------------------------------------------------------
# 公共入口
# ---------------------------------------------------------------------------

def count_input_tokens(
    client: Anthropic,
    *,
    model_id: str,
    system: str,
    messages: list,
    tools: list,
) -> int:
    """
    返回下次 messages.create 所需的 input_tokens。
    优先调 Anthropic 官方 count_tokens；若代理返回 404，回退到本地估算。
    """
    try:
        result = client.messages.count_tokens(
            model=model_id,
            system=system,
            messages=messages,
            tools=tools,
        )
        log.info("input_tokens (api): %s", result.input_tokens)
        return result.input_tokens
    except Exception as exc:
        if "404" in str(exc) or "Not Found" in str(exc):
            est = _estimate_input_tokens(system=system, messages=messages, tools=tools)
            log.info("input_tokens (estimate, count_tokens unavailable): %s", est)
            return est
        raise
