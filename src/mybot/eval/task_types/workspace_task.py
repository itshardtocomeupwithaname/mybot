from __future__ import annotations

import time
from dataclasses import replace

from mybot.agent import agent_loop
from mybot.config import Settings, system_prompt
from mybot.eval.models import TaskExecutionResult, ToolCallRecord
from mybot.session import Session
from mybot.token_tracker import TokenTracker
from mybot.tools.definitions import build_tool_registry


def run_workspace_task(task, *, settings: Settings, client, workspace_path, mcp_manager=None) -> TaskExecutionResult:
    task_settings = replace(settings, workdir=workspace_path)
    tool_trace: list[ToolCallRecord] = []
    handlers, tools = build_tool_registry(task_settings, client, mcp_manager=mcp_manager)
    wrapped_handlers = _wrap_handlers(handlers, tool_trace)
    tracker = TokenTracker(model_id=task_settings.model_id)
    session = Session.empty(f"eval-{task.id}")
    session.title = task.id
    session.messages.append({"role": "user", "content": task.prompt})
    system = system_prompt(task_settings, mcp_tools=[])

    started_at = time.perf_counter()
    error = None
    try:
        agent_loop(
            session,
            settings=task_settings,
            client=client,
            system=system,
            tool_handlers=wrapped_handlers,
            tools=tools,
            console=None,
            tracker=tracker,
        )
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    duration_ms = int((time.perf_counter() - started_at) * 1000)
    return TaskExecutionResult(
        workspace_path=workspace_path,
        final_answer=_extract_final_answer(session),
        tool_calls=tool_trace,
        request_count=tracker.request_count,
        input_tokens=tracker.input_tokens,
        output_tokens=tracker.output_tokens,
        duration_ms=duration_ms,
        error=error,
    )


def _wrap_handlers(raw_handlers, trace: list[ToolCallRecord]):
    wrapped = {}
    for name, handler in raw_handlers.items():
        def _make(name, handler):
            def _wrapped(**kwargs):
                try:
                    output = handler(**kwargs)
                    status = "error" if str(output).startswith("Error:") else "success"
                    trace.append(ToolCallRecord(name=name, input=dict(kwargs), status=status, output_preview=str(output)[:300]))
                    return output
                except Exception as exc:
                    trace.append(ToolCallRecord(name=name, input=dict(kwargs), status="error", output_preview=str(exc)[:300]))
                    raise
            return _wrapped
        wrapped[name] = _make(name, handler)
    return wrapped


def _extract_final_answer(session: Session) -> str:
    if not session.messages:
        return ""
    content = session.messages[-1].get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        texts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                texts.append(str(block.get("text") or ""))
        return "\n".join(text.strip() for text in texts if text.strip()).strip()
    return str(content).strip()
