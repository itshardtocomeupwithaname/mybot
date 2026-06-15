from __future__ import annotations

import time
from dataclasses import replace

from mybot.runtime.agent import agent_loop
from mybot.app.prompt import system_prompt
from mybot.eval.models import TaskExecutionResult, ToolCallRecord
from mybot.planning.intent import classify_intent
from mybot.planning.planner import AgentPlan, create_plan, format_plan_for_system
from mybot.sessions import Session
from mybot.runtime.token_tracker import TokenTracker
from mybot.tools.definitions import build_tool_registry

from mybot.eval.task_types.workspace_task import _EVAL_EXECUTION_GUIDE, _classify_failure_category, _filter_eval_tools, _is_standalone_cd

from .base import EvalExecutionStrategy

_PLAN_METADATA_KEY = "current_plan"
_PLAN_STATUS_METADATA_KEY = "plan_status"


def _build_system_guide() -> str:
    return "\n".join(
        [
            "# Eval execution rules",
            "",
            "- This is a build task. Create the required files first, then fill in behavior.",
            "- Create only files explicitly required by SPEC.md or the task prompt.",
            "- Do not add alternate entry points, dependency files, helper scripts, or extra wrappers unless SPEC.md explicitly requires them.",
            "- Use the approved plan as the implementation order.",
            "- Do not stay in broad exploration once the required file structure is clear.",
            "- Prefer creating the required scaffold early so verification can begin sooner.",
            "- Prefer Python standard library implementations unless the task explicitly requires an external framework.",
            "- Do not assume packages such as Flask or FastAPI are installed unless the workspace already proves it.",
            "- If a smoke test launches `python app.py`, make that path work directly without extra setup steps.",
            "- After the scaffold exists, implement behavior and then verify with smoke tests.",
            "- When all checks should pass, reply with exactly `done`.",
            "- Default to the same language as the task prompt; use Chinese when the task is written in Chinese.",
            "- EFFICIENCY: Read SPEC.md once, then write files. Do not re-read files you just wrote.",
            "- EFFICIENCY: Do not glob/read the directory after writing. Move to the next file immediately.",
            "- EFFICIENCY: Each file should be written in a single write_file call. Do not write then re-read to verify.",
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
    return format_plan_for_system(plan).replace("## Current Plan", "## Approved Plan", 1) + "\nFollow this approved build plan. Create required files early, then implement behavior, then verify."


def _make_scaffold_prompt(task) -> str:
    return (
        "进入 scaffold 阶段。读完 SPEC.md 后立即用 write_file 创建所有必需文件，"
        "不要反复 read_file 或 glob 探索目录。每个文件只写一次，写完就进入下一个。"
        "只创建 SPEC.md 明确要求的文件，不要创建额外入口、依赖文件或包装脚本。"
        "此阶段目标：尽快让所有必需文件存在。"
    )


def _make_implement_prompt(task) -> str:
    return (
        "进入 implement 阶段。现在补齐业务逻辑、路由、持久化、模板和静态资源内容，"
        "让 smoke test 涉及的接口和页面行为完整可用。"
    )


def _make_verify_prompt() -> str:
    return "进入 verify 阶段。优先运行 smoke test 或相关验证命令；若失败，做必要的小修复；若已通过，只回复 done。"


def _has_required_file_work(tool_calls: list[ToolCallRecord], start_index: int) -> bool:
    file_tools = {"write_file", "replace_in_file", "apply_patch"}
    return any(call.name in file_tools and call.status == "success" for call in tool_calls[start_index:])


def _modified_count(tool_calls: list[ToolCallRecord], start_index: int) -> int:
    file_tools = {"write_file", "replace_in_file", "apply_patch"}
    return sum(1 for call in tool_calls[start_index:] if call.name in file_tools and call.status == "success")


def _has_useful_progress(tool_calls: list[ToolCallRecord], start_index: int) -> bool:
    useful_tools = {"write_file", "replace_in_file", "apply_patch", "bash"}
    return any(call.name in useful_tools and call.status == "success" for call in tool_calls[start_index:])


def _wrap_handlers(raw_handlers, trace: list[ToolCallRecord]):
    seen_file_views: set[str] = set()
    read_counts: dict[str, int] = {}
    wrapped = {}
    for name, handler in raw_handlers.items():
        def _make(name, handler):
            def _wrapped(**kwargs):
                try:
                    if name == "read_file":
                        path = str(kwargs.get("path", "")).strip().lower()
                        read_counts[path] = read_counts.get(path, 0) + 1
                        if read_counts[path] > 4:
                            return f"Error: eval guard blocked repeated read_file ({path} read {read_counts[path]} times). Move on to implementation or verification."

                    if name == "bash":
                        cmd = str(kwargs.get("command", "")).strip()
                        if _is_standalone_cd(cmd):
                            return "Error: eval guard blocked standalone cd. The current working directory is already the task workspace."
                        lower = cmd.lower()
                        is_type_view = lower.startswith("type ") or lower.startswith("cmd /c type ")
                        is_probe_script = lower.startswith("python -c") and (
                            "read_text" in lower or "os.listdir" in lower or "rglob" in lower or "get-content" in lower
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


class PlanThenExecuteStrategy(EvalExecutionStrategy):
    def execute(self, task, *, settings, client, workspace_path, mcp_manager=None):
        task_settings = replace(
            settings,
            workdir=workspace_path,
            token_threshold=min(settings.token_threshold, 40000),
            keep_recent=min(settings.keep_recent, 1),
            summarize_tail_messages=min(settings.summarize_tail_messages, 2),
            tool_result_max_chars=min(settings.tool_result_max_chars, 5000),
        )
        tool_trace: list[ToolCallRecord] = []
        handlers, tools = build_tool_registry(task_settings, client, mcp_manager=mcp_manager)
        handlers, tools = _filter_eval_tools(handlers, tools)
        wrapped_handlers = _wrap_handlers(handlers, tool_trace)
        tracker = TokenTracker(model_id=task_settings.model_id)
        session = Session.empty(f"eval-{task.id}")
        session.title = task.id
        session.messages.append({"role": "user", "content": f"{_EVAL_EXECUTION_GUIDE}\n\n{task.prompt}"})
        system = f"{system_prompt(task_settings, mcp_tools=[])}\n\n{_build_system_guide()}"
        phase_summary: list[str] = []
        approved_plan = _build_eval_plan(task, task_settings, client)
        if approved_plan is not None:
            session.metadata[_PLAN_METADATA_KEY] = approved_plan.model_dump(mode="json")
            session.metadata[_PLAN_STATUS_METADATA_KEY] = "approved"
            system = f"{system}\n\n{_approved_plan_prompt(approved_plan)}"
            phase_summary.append(f"plan: success ({len(approved_plan.steps)} steps)")
        else:
            phase_summary.append("plan: skipped")

        started_at = time.perf_counter()
        error = None
        try:
            plan_budget = int(task.execution.phase_limits.get("plan", 0) or 0)
            remaining_requests = max(1, task.execution.max_requests - plan_budget)
            scaffold_default = max(8, remaining_requests // 4)
            scaffold_budget = int(task.execution.phase_limits.get("scaffold", scaffold_default) or scaffold_default)
            implement_default = max(18, remaining_requests - scaffold_budget - 8)
            implement_budget = int(task.execution.phase_limits.get("implement", implement_default) or implement_default)
            scaffold_budget = max(1, min(scaffold_budget, remaining_requests - 2))
            implement_budget = max(1, min(implement_budget, remaining_requests - scaffold_budget - 1))
            verify_budget = max(1, remaining_requests - scaffold_budget - implement_budget)

            session.messages.append({"role": "user", "content": _make_scaffold_prompt(task)})
            phase_summary.append(f"scaffold: budget={scaffold_budget}")
            scaffold_start = len(tool_trace)
            agent_loop(
                session,
                settings=task_settings,
                client=client,
                system=system,
                tool_handlers=wrapped_handlers,
                tools=tools,
                console=None,
                tracker=tracker,
                max_requests=scaffold_budget,
            )
            if not _has_required_file_work(tool_trace, scaffold_start):
                raise RuntimeError("no_scaffold_progress")
            phase_summary.append(f"scaffold: progress detected ({_modified_count(tool_trace, scaffold_start)} edits)")

            session.messages.append({"role": "user", "content": _make_implement_prompt(task)})
            phase_summary.append(f"implement: budget={implement_budget}")
            implement_start = len(tool_trace)
            agent_loop(
                session,
                settings=task_settings,
                client=client,
                system=system,
                tool_handlers=wrapped_handlers,
                tools=tools,
                console=None,
                tracker=tracker,
                max_requests=scaffold_budget + implement_budget,
            )
            if not _has_useful_progress(tool_trace, implement_start):
                phase_summary.append("implement: no new progress")
            else:
                phase_summary.append(f"implement: progress detected ({_modified_count(tool_trace, implement_start)} edits)")

            session.messages.append({"role": "user", "content": _make_verify_prompt()})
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
                max_requests=scaffold_budget + implement_budget + verify_budget,
            )
        except Exception as exc:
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
