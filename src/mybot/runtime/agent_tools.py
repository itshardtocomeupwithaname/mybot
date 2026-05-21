"""Tool execution helpers for the runtime agent."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from rich.console import Console
from rich.prompt import Confirm

from mybot.app.config import Settings
from mybot.app.logging_setup import log_tool_event
from mybot.llm.adapter import LLMClient, LLMResponse
from mybot.llm.model_ref import model_ref_from_settings
from mybot.runtime.bash_approval import (
    PENDING_BASH_APPROVAL_KEY,
    format_blocked_text,
    format_approval_request_text as format_bash_approval_request_text,
    parse_bash_tool_payload,
    pending_approval_from_payload,
)
from mybot.runtime.agent_context import _ensure_context_under_threshold, _truncate_tool_result
from mybot.runtime.file_approval import (
    PENDING_FILE_READ_APPROVAL_KEY,
    format_approval_request_text as format_file_read_approval_request_text,
    parse_file_read_tool_payload,
    pending_approval_from_payload as pending_file_read_approval_from_payload,
)
from mybot.runtime.tool_ui import render_tool_finish, render_tool_start
from mybot.sessions import Session
from mybot.tools.definitions import ToolHandlers

log = logging.getLogger(__name__)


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


@dataclass(frozen=True)
class ToolExecutionResult:
    manual_compact: bool = False
    stop_agent: bool = False
    assistant_text: str | None = None


def _emit_tool_event(callback: ToolEventCallback | None, event: ToolEvent) -> None:
    if callback is None:
        return
    try:
        callback(event)
    except Exception as exc:
        log.warning("tool event callback failed: %s", exc, exc_info=True)


def _execute_tool_blocks(
    *,
    response: LLMResponse,
    session: Session,
    settings: Settings,
    client: LLMClient,
    system: str,
    tools: list,
    tool_handlers: ToolHandlers,
    history_path: Path,
    console: Console | None,
    tool_event_callback: ToolEventCallback | None,
) -> bool:
    """Execute all tool_use blocks and return execution control signals."""
    results: list = []
    manual_compact = False
    stop_agent = False
    assistant_text: str | None = None
    for block in response.content:
        if block.type != "tool_use":
            continue
        tool_input = dict(block.input)
        try:
            render_tool_start(console, block.name, tool_input)
        except Exception as e:
            log.warning("tool start render failed: %s", e)
        _emit_tool_event(
            tool_event_callback,
            ToolEvent(phase="start", tool_name=block.name, tool_input=tool_input),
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
                    bash_payload = parse_bash_tool_payload(output) if block.name == "bash" else None
                    file_payload = parse_file_read_tool_payload(output) if block.name == "read_file" else None
                    if bash_payload is not None:
                        output, status, error_message, stop_agent, assistant_text = _handle_bash_payload(
                            payload=bash_payload,
                            tool_use_id=block.id,
                            tool_input=tool_input,
                            handler=handler,
                            console=console,
                            session=session,
                        )
                    elif file_payload is not None:
                        output, status, error_message, stop_agent, assistant_text = _handle_file_read_payload(
                            payload=file_payload,
                            tool_use_id=block.id,
                            tool_input=tool_input,
                            handler=handler,
                            console=console,
                            session=session,
                        )
                    elif str(output).startswith("Error:"):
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
                "content": _truncate_tool_result(str(output), settings.tool_result_max_chars),
            }
        )
        if stop_agent:
            break

    session.messages.append({"role": "user", "content": results, "model": model_ref_from_settings(settings).to_dict()})

    if stop_agent and assistant_text:
        return ToolExecutionResult(manual_compact=manual_compact, stop_agent=True, assistant_text=assistant_text)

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
    return ToolExecutionResult(manual_compact=manual_compact)


def _handle_bash_payload(
    *,
    payload: dict[str, Any],
    tool_use_id: str,
    tool_input: dict[str, Any],
    handler: Callable[..., str],
    console: Console | None,
    session: Session,
) -> tuple[str, str, str | None, bool, str | None]:
    kind = str(payload.get("kind") or "")
    if kind == "bash.authorization_required":
        if console is not None:
            approved = Confirm.ask(
                "[bold]该 bash 命令需要授权，是否继续执行？[/]",
                default=False,
            )
            if approved:
                approved_input = {**tool_input, "approval_override": True}
                approved_output = handler(**approved_input)
                return approved_output, "success", None, False, None
            declined = "User declined bash command execution"
            return declined, "success", None, False, None
        payload = {**payload, "tool_use_id": tool_use_id}
        session.metadata[PENDING_BASH_APPROVAL_KEY] = pending_approval_from_payload(payload)
        text = format_bash_approval_request_text(payload)
        return text, "success", None, True, text
    text = format_blocked_text(payload)
    return text, "error", text, False, None


def _handle_file_read_payload(
    *,
    payload: dict[str, Any],
    tool_use_id: str,
    tool_input: dict[str, Any],
    handler: Callable[..., str],
    console: Console | None,
    session: Session,
) -> tuple[str, str, str | None, bool, str | None]:
    if console is not None:
        approved = Confirm.ask(
            "[bold]该文件在工作区之外，是否授权读取一次？[/]",
            default=False,
        )
        if approved:
            approved_input = {**tool_input, "approval_override": True}
            approved_output = handler(**approved_input)
            return approved_output, "success", None, False, None
        declined = "User declined outside-workspace file read"
        return declined, "success", None, False, None
    payload = {**payload, "tool_use_id": tool_use_id}
    session.metadata[PENDING_FILE_READ_APPROVAL_KEY] = pending_file_read_approval_from_payload(payload)
    text = format_file_read_approval_request_text(payload)
    return text, "success", None, True, text
