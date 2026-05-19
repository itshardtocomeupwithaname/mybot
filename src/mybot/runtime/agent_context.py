"""Agent request-context helpers: history path, API message building, compaction."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from mybot.app.config import Settings
from mybot.compaction.auto import consolidate_session
from mybot.compaction.estimate import count_input_tokens
from mybot.compaction.micro import micro_compact
from mybot.llm.adapter import LLMClient
from mybot.llm.model_ref import ModelRef, model_ref_from_settings
from mybot.llm.provider_policy import get_provider_policy, summarize_request_message
from mybot.sessions import METADATA_CONSOLIDATED_PREFIX, Session, safe_session_filename

log = logging.getLogger(__name__)

_BASE64_PATTERN = re.compile(r"data:image/[a-zA-Z+]+;base64,[A-Za-z0-9+/=]{100,}")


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


def _history_path_for_session(settings: Settings, session: Session) -> Path:
    return (settings.state_dir / "history" / f"{safe_session_filename(session.key)}.md").resolve()


def normalize_message_for_target(msg: dict, *, target: ModelRef) -> dict:
    policy = get_provider_policy(profile=target.profile, api_type=target.api_type)
    return policy.prepare_message(msg=msg, target=target)


def normalize_messages_for_target(messages: list[dict], *, target: ModelRef) -> list[dict]:
    return [
        normalize_message_for_target(msg, target=target)
        for msg in messages
        if isinstance(msg, dict) and msg.get("role") in ("user", "assistant")
    ]


def build_api_messages(session: Session, *, target: ModelRef) -> list:
    tail = session.messages[session.last_consolidated :]
    for idx, msg in enumerate(tail):
        if not isinstance(msg, dict):
            continue
        source = msg.get("model") if isinstance(msg.get("model"), dict) else None
        log.info(
            "request_view.raw session=%s idx=%s source=%s summary=%s",
            session.key,
            idx,
            source,
            summarize_request_message(msg),
        )
    prefix = session.metadata.get(METADATA_CONSOLIDATED_PREFIX)
    if session.last_consolidated > 0 and prefix and str(prefix).strip():
        bridge = (
            "Understood. The messages after this are the recent conversation, "
            "preserved verbatim."
        )
        result = normalize_messages_for_target([
            {"role": "user", "content": str(prefix)},
            {"role": "assistant", "content": bridge},
            *list(tail),
        ], target=target)
    else:
        result = normalize_messages_for_target(list(tail), target=target)

    for idx, msg in enumerate(result):
        log.info(
            "request_view.final session=%s idx=%s target=%s summary=%s",
            session.key,
            idx,
            target,
            summarize_request_message(msg),
        )
    return result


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
    min_k = settings.consolidate_min_tail_messages
    max_steps = settings.consolidate_max_rounds
    cur_k = max(min_k, settings.summarize_tail_messages)
    last_tokens = 0
    steps = 0

    while steps < max_steps:
        target = model_ref_from_settings(settings)
        api_messages = build_api_messages(session, target=target)
        last_tokens = count_input_tokens(
            client,
            model_id=settings.model_id,
            system=system,
            messages=api_messages,
            tools=tools,
        )
        if last_tokens <= threshold:
            return

        window = session.messages[session.last_consolidated :]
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

        if cur_k >= n:
            if n <= min_k:
                log.warning(
                    "cannot consolidate: window n=%s <= consolidate_min_tail_messages=%s",
                    n,
                    min_k,
                )
                return
            cur_k = min(n - 1, max(min_k, cur_k // 2))
            steps += 1
            continue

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
            log.warning("consolidate_session returned False; halving tail target k")
            cur_k = max(min_k, cur_k // 2)
            continue

        api_messages = build_api_messages(session, target=target)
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
