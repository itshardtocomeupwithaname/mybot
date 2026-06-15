from __future__ import annotations

import time
from dataclasses import replace

from mybot.runtime.agent import agent_loop
from mybot.app.prompt import system_prompt
from mybot.eval.models import TaskExecutionResult, ToolCallRecord
from mybot.planning.intent import classify_intent
from mybot.planning.planner import AgentPlan, create_plan, format_plan_for_system, replan
from mybot.sessions import Session
from mybot.runtime.token_tracker import TokenTracker
from mybot.tools.definitions import build_tool_registry

from mybot.eval.task_types.workspace_task import _EVAL_EXECUTION_GUIDE, _classify_failure_category, _filter_eval_tools, _is_standalone_cd

from .base import EvalExecutionStrategy

_PLAN_METADATA_KEY = "current_plan"
_PLAN_STATUS_METADATA_KEY = "plan_status"


def _fixup_system_guide() -> str:
    return "\n".join(
        [
            "# Eval execution rules",
            "",
            "- Use the shortest path to passing checks.",
            "- This is a repair task, not a greenfield build.",
            "- Read `smoke_test.py` early and use the failing assertion to drive the next patch.",
            "- Focus on the business-path modules before any broad search.",
            "- Once core modules have been read, edit them immediately instead of continuing to read.",
            "- Do not create probe, listing, debug, or temporary files.",
            "- Re-run verification only after a concrete fix.",
            "- When all checks should pass, reply with exactly `done`.",
            "- Default to the same language as the task prompt; use Chinese when the task is written in Chinese.",
        ]
    )


def _build_eval_plan(task, settings, client) -> AgentPlan | None:
    try:
        policy = classify_intent(task.prompt, client=None, use_llm_fallback=False)
        return create_plan(
            client,
            model_id=settings.model_id,
            user_goal=task.prompt,
            policy=policy,
            workspace_hint=str(settings.workdir),
        )
    except Exception:
        return None


def _approved_plan_prompt(plan: AgentPlan) -> str:
    return format_plan_for_system(plan).replace("## Current Plan", "## Approved Plan", 1) + "\nUse this approved fixup plan as the execution order. Do not keep re-reading the same files once the plan is clear."


def _latest_failure_summary(tool_calls: list[ToolCallRecord]) -> str:
    for call in reversed(tool_calls):
        if call.status == "error":
            return f"Latest failing tool: {call.name}\nInput: {call.input}\nOutput: {call.output_preview}"
    return "Verification failed without a captured tool error. Focus on the latest smoke/test failure."


def _wrap_handlers(raw_handlers, trace: list[ToolCallRecord]):
    seen_file_views: set[str] = set()
    read_counts: dict[str, int] = {}
    consecutive_reads_no_write = 0
    max_reads_per_file = 3
    max_consecutive_reads = 6
    wrapped = {}
    for name, handler in raw_handlers.items():
        def _make(name, handler):
            nonlocal consecutive_reads_no_write
            def _wrapped(**kwargs):
                nonlocal consecutive_reads_no_write
                try:
                    if name == "read_file":
                        path = str(kwargs.get("path", "")).strip().lower()
                        read_counts[path] = read_counts.get(path, 0) + 1
                        consecutive_reads_no_write += 1
                        if read_counts[path] > max_reads_per_file:
                            return (
                                f"Error: eval guard blocked repeated read_file ({path} read {read_counts[path]} times). "
                                "Use write_file or replace_in_file to fix the code."
                            )
                        if consecutive_reads_no_write > max_consecutive_reads:
                            return (
                                "Error: eval guard detected read-only loop. "
                                "Use write_file or replace_in_file to apply your fixes now."
                            )

                    if name == "bash":
                        cmd = str(kwargs.get("command", "")).strip()
                        if _is_standalone_cd(cmd):
                            return "Error: eval guard blocked standalone cd. The current working directory is already the task workspace."
                        lower = cmd.lower()
                        is_type_view = lower.startswith("type ") or lower.startswith("cmd /c type ")
                        is_probe_script = lower.startswith("python -c") and (
                            "path(" in lower or "os.getcwd" in lower or "rglob" in lower or "os.listdir" in lower or "read_text" in lower
                        )
                        if is_type_view or is_probe_script:
                            normalized = lower
                            if is_type_view:
                                bare = cmd
                                for prefix in ("cmd /c type ", "cmd /c type\t", "type "):
                                    if bare.lower().startswith(prefix.lower()):
                                        bare = bare[len(prefix):]
                                        break
                                bare = bare.split("2>nul")[0].split("2>&1")[0].split(">")[0].split("|")[0].strip()
                                normalized = f"type:{bare.lower()}"
                            if normalized in seen_file_views:
                                return f"Error: eval guard blocked repeated bash file-viewing command: {cmd}"
                            seen_file_views.add(normalized)

                    if name in ("write_file", "replace_in_file", "apply_patch", "bash"):
                        consecutive_reads_no_write = 0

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


def _make_read_only_handlers(raw_handlers):
    allowed = {"read_file", "glob", "grep", "bash"}
    return {name: handler for name, handler in raw_handlers.items() if name in allowed}


def _make_read_only_tools(tools: list[dict]) -> list[dict]:
    allowed = {"read_file", "glob", "grep", "bash"}
    return [tool for tool in tools if str(tool.get("name") or "") in allowed]


def _has_edit_calls(tool_calls: list[ToolCallRecord], start_index: int) -> bool:
    edit_tools = {"write_file", "replace_in_file", "apply_patch"}
    return any(call.name in edit_tools and call.status == "success" for call in tool_calls[start_index:])


class FixupStrictStrategy(EvalExecutionStrategy):
    def execute(self, task, *, settings, client, workspace_path, mcp_manager=None):
        task_settings = replace(
            settings,
            workdir=workspace_path,
            token_threshold=min(settings.token_threshold, 30000),
            keep_recent=min(settings.keep_recent, 1),
            summarize_tail_messages=min(settings.summarize_tail_messages, 2),
            tool_result_max_chars=min(settings.tool_result_max_chars, 4000),
        )
        tool_trace: list[ToolCallRecord] = []
        handlers, tools = build_tool_registry(task_settings, client, mcp_manager=mcp_manager)
        handlers, tools = _filter_eval_tools(handlers, tools)
        wrapped_handlers = _wrap_handlers(handlers, tool_trace)
        tracker = TokenTracker(model_id=task_settings.model_id)
        session = Session.empty(f"eval-{task.id}")
        session.title = task.id
        session.messages.append({"role": "user", "content": f"{_EVAL_EXECUTION_GUIDE}\n\n{task.prompt}"})
        system = f"{system_prompt(task_settings, mcp_tools=[])}\n\n{_fixup_system_guide()}"
        phase_summary: list[str] = []
        current_plan = None
        approved_plan = _build_eval_plan(task, task_settings, client)
        if approved_plan is not None:
            session.metadata[_PLAN_METADATA_KEY] = approved_plan.model_dump(mode="json")
            session.metadata[_PLAN_STATUS_METADATA_KEY] = "approved"
            system = f"{system}\n\n{_approved_plan_prompt(approved_plan)}"
            phase_summary.append(f"plan: success ({len(approved_plan.steps)} steps)")
            current_plan = approved_plan
        else:
            phase_summary.append("plan: skipped")

        started_at = time.perf_counter()
        error = None
        try:
            plan_budget = int(task.execution.phase_limits.get("plan", 0) or 0)
            remaining_requests = max(1, task.execution.max_requests - plan_budget)
            diagnose_budget = int(task.execution.phase_limits.get("diagnose", max(12, remaining_requests // 4)) or max(12, remaining_requests // 4))
            edit_default = max(16, remaining_requests // 2)
            edit_budget = int(task.execution.phase_limits.get("edit", edit_default) or edit_default)
            verify_default = max(8, remaining_requests - edit_budget - diagnose_budget)
            verify_budget = int(task.execution.phase_limits.get("verify", verify_default) or verify_default)
            diagnose_budget = max(1, min(diagnose_budget, remaining_requests - 2))
            edit_budget = max(1, min(edit_budget, remaining_requests - diagnose_budget - 1))
            verify_budget = max(1, remaining_requests - diagnose_budget - edit_budget)

            phase_summary.append(f"diagnose: budget={diagnose_budget}")
            read_only_handlers = _make_read_only_handlers(wrapped_handlers)
            read_only_tools = _make_read_only_tools(tools)
            agent_loop(
                session,
                settings=task_settings,
                client=client,
                system=system,
                tool_handlers=read_only_handlers,
                tools=read_only_tools,
                console=None,
                tracker=tracker,
                max_requests=min(task.execution.max_requests, diagnose_budget),
            )

            phase_summary.append(f"edit: budget={edit_budget}")
            edit_trace_start = len(tool_trace)
            agent_loop(
                session,
                settings=task_settings,
                client=client,
                system=system,
                tool_handlers=wrapped_handlers,
                tools=tools,
                console=None,
                tracker=tracker,
                max_requests=min(task.execution.max_requests, diagnose_budget + edit_budget),
            )
            if not _has_edit_calls(tool_trace, edit_trace_start):
                phase_summary.append("edit: skipped")
            else:
                phase_summary.append("edit: progress detected")

            session.messages.append(
                {
                    "role": "user",
                    "content": (
                        "进入 verify 阶段。现在优先运行 smoke test 或相关验证命令，"
                        "根据结果做必要的小修复；如果已经通过，请只回复 done。"
                    ),
                }
            )
            phase_summary.append(f"verify: budget={verify_budget}")
            agent_loop(
                session,
                settings=task_settings,
                client=client,
                system=system,
                tool_handlers=wrapped_handlers,
                tools=tools,
                console=None,
                tracker=tracker,
                max_requests=min(task.execution.max_requests, diagnose_budget + edit_budget + verify_budget),
            )
        except Exception as exc:
            if current_plan is not None and task.execution.allow_replan and task.execution.replan_limit > 0:
                phase_summary.append("replan: attempt=1")
                try:
                    revised = replan(
                        client,
                        model_id=task_settings.model_id,
                        user_goal=task.prompt,
                        current_plan=current_plan,
                        progress_summary=_latest_failure_summary(tool_trace),
                    )
                    session.metadata[_PLAN_METADATA_KEY] = revised.model_dump(mode="json")
                    session.metadata[_PLAN_STATUS_METADATA_KEY] = "approved"
                    system = f"{system_prompt(task_settings, mcp_tools=[])}\n\n{_fixup_system_guide()}\n\n{_approved_plan_prompt(revised)}"
                    phase_summary.append(f"replan: success ({len(revised.steps)} steps)")
                    tracker_before = tracker.request_count
                    agent_loop(
                        session,
                        settings=task_settings,
                        client=client,
                        system=system,
                        tool_handlers=wrapped_handlers,
                        tools=tools,
                        console=None,
                        tracker=tracker,
                        max_requests=min(task.execution.max_requests, tracker_before + max(8, verify_budget)),
                    )
                    phase_summary.append("replan_verify: completed")
                    error = None
                except Exception as replan_exc:
                    phase_summary.append(f"replan: failed ({type(replan_exc).__name__})")
                    phase_summary.append(f"verify: budget={verify_budget}")
                    agent_loop(
                        session,
                        settings=task_settings,
                        client=client,
                        system=system,
                        tool_handlers=wrapped_handlers,
                        tools=tools,
                        console=None,
                        tracker=tracker,
                        max_requests=min(task.execution.max_requests, max(6, verify_budget)),
                    )
                    if error is None:
                        error = f"{type(replan_exc).__name__}: {replan_exc}"
                    phase_summary.append("verify: completed after replan failure")
            else:
                error = f"{type(exc).__name__}: {exc}"
                phase_summary.append(f"phase_failed: {type(exc).__name__}")
        else:
            phase_summary.append("verify: completed")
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
            strategy=task.execution.strategy,
            failure_category=_classify_failure_category(error),
            phase_summary=phase_summary,
        )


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
