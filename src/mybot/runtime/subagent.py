"""Isolated sub-agent: fresh message list, non-streaming create, subset tools."""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

from mybot.app.config import Settings
from mybot.llm.adapter import LLMClient
from mybot.llm.model_ref import model_ref_from_settings
from mybot.app.logging_setup import log_tool_event

log = logging.getLogger(__name__)

ToolHandlers = dict[str, Callable[..., str]]


def build_subagent_system(settings: Settings) -> str:
    workspace = str(settings.workdir.resolve())
    return f"""You are a **sub-task worker** invoked by the main mybot agent. You have a **fresh context**: only this task and tool results below—no access to the parent conversation.

**Workspace (sandbox root):** `{workspace}`
- Paths for file tools and bash cwd are under this directory.

Use tools when needed to inspect the workspace, run commands, or look up the web. Work methodically; prefer small, verifiable steps.

**Output for the parent:** When you finish, reply with a **concise summary** the parent agent can use (key findings, paths, commands, errors). Do **not** dump huge raw file contents unless the parent task explicitly requires it. Keep the final message focused and actionable.

**Safety:** Do not exfiltrate secrets; avoid destructive actions unless the task requires them; on Windows/POSIX, respect the host environment (encoding, shell)."""


class SubagentManager:

    def __init__(
        self,
        *,
        settings: Settings,
        client: LLMClient,
        child_tools: list[dict[str, Any]],
        child_handlers: ToolHandlers,
        max_tool_rounds: int = 30,
        max_tool_result_chars: int = 20000,
    ) -> None:
        self._settings = settings
        self._client = client
        self._child_tools = child_tools
        self._child_handlers = child_handlers
        self._system = build_subagent_system(settings)
        self._max_tool_rounds = max_tool_rounds
        self._max_tool_result_chars = max_tool_result_chars

    def run(self, prompt: str) -> str:
        model_ref = model_ref_from_settings(self._settings).to_dict()
        sub_messages: list = [{"role": "user", "content": prompt, "model": model_ref}]
        response = None
        for _ in range(self._max_tool_rounds):
            response = self._client.create(
                model=self._settings.model_id,
                system=self._system,
                messages=sub_messages,
                tools=self._child_tools,
                max_tokens=self._settings.max_tokens,
            )
            assistant_msg = {"role": "assistant", "content": [b.to_dict() for b in response.content], "model": model_ref}
            if response.provider_metadata:
                assistant_msg["provider_metadata"] = response.provider_metadata
            sub_messages.append(assistant_msg)
            if response.stop_reason != "tool_use":
                break

            results: list = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                handler = self._child_handlers.get(block.name)
                started_at = time.perf_counter()
                try:
                    if handler:
                        output = handler(**block.input)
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
                returned_output = str(output)[: self._max_tool_result_chars]
                log_tool_event(
                    logger=log,
                    session_key=None,
                    agent_scope="subagent",
                    tool_name=block.name,
                    tool_use_id=block.id,
                    tool_input=block.input,
                    status=status,
                    duration_ms=duration_ms,
                    result=output,
                    error_message=error_message,
                    returned_length=len(returned_output),
                )
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": returned_output,
                    }
                )
            sub_messages.append({"role": "user", "content": results, "model": model_ref})

        if response is None:
            return "(no summary)"
        text = "".join(
            b.text for b in response.content if b.type == "text"
        )
        log.info("subagent return > text: %s", text)
        return text if text.strip() else "(no summary)"
