"""统计输入 token 数。

优先使用 LLMClient.count_tokens()；若 provider 不支持（返回 None）或返回 404，
回退到基于字符数的粗略估算（英文约 4 字符/token，中文约 1.5 字符/token）。
"""

from __future__ import annotations

import json
import logging

from mybot.llm.adapter import LLMClient

log = logging.getLogger(__name__)


def _estimate_tokens(text: str) -> int:
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    latin = len(text) - cjk
    return int(cjk / 1.5 + latin / 4)


def _estimate_input_tokens(
    *,
    system: str,
    messages: list,
    tools: list,
) -> int:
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


def count_input_tokens(
    client: LLMClient,
    *,
    model_id: str,
    system: str,
    messages: list,
    tools: list,
) -> int:
    """返回下次 API 调用所需的 input_tokens。

    优先调 client.count_tokens()；若返回 None 或异常，回退到本地估算。
    """
    try:
        result = client.count_tokens(
            model=model_id,
            system=system,
            messages=messages,
            tools=tools,
        )
        if result is not None:
            log.info("input_tokens (api): %s", result)
            return result
    except Exception as exc:
        log.debug("count_tokens API call failed, falling back to estimate: %s", exc)
    est = _estimate_input_tokens(system=system, messages=messages, tools=tools)
    log.info("input_tokens (estimate): %s", est)
    return est
