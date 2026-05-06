"""Plan/mode metadata, prompt session, and plan lifecycle handlers."""

from __future__ import annotations

import logging
from pathlib import Path

from prompt_toolkit import PromptSession
from prompt_toolkit.formatted_text import ANSI
from prompt_toolkit.key_binding import KeyBindings
from rich.panel import Panel
from rich.text import Text

from mybot.cli._console import console

from mybot.planning.intent import classify_intent
from mybot.planning.planner import AgentPlan, create_plan_text, format_plan_for_system, parse_plan_text, replan
from mybot.planning.progress import classify_step_type
from mybot.sessions import Session

log = logging.getLogger(__name__)

_PLAN_METADATA_KEY = "current_plan"
_PLAN_STATUS_METADATA_KEY = "plan_status"
_MODE_METADATA_KEY = "mode"


def _current_mode(session: Session) -> str:
    mode = session.metadata.get(_MODE_METADATA_KEY) if isinstance(session.metadata, dict) else None
    return str(mode) if isinstance(mode, str) and mode.strip() else "build"


def _current_plan_status(session: Session) -> str:
    status = session.metadata.get(_PLAN_STATUS_METADATA_KEY) if isinstance(session.metadata, dict) else None
    return str(status) if isinstance(status, str) and status.strip() else "none"


def _toggle_agent_mode(session: Session) -> tuple[str, str]:
    current_mode = _current_mode(session)
    if current_mode == "build":
        session.metadata[_MODE_METADATA_KEY] = "plan"
        return "plan", _current_plan_status(session)
    if session.metadata.get(_PLAN_STATUS_METADATA_KEY) == "draft":
        session.metadata[_PLAN_STATUS_METADATA_KEY] = "approved"
    session.metadata[_MODE_METADATA_KEY] = "build"
    return "build", _current_plan_status(session)


def _prompt_prefix(session: Session) -> str:
    mode = _current_mode(session).upper()
    if mode == "PLAN":
        return "\x1b[33m[PLAN]\x1b[0m › "
    return "\x1b[34m[BUILD]\x1b[0m › "


def _create_repl_prompt_session(session: Session) -> PromptSession:
    bindings = KeyBindings()

    @bindings.add("tab")
    def _(event) -> None:
        _toggle_agent_mode(session)
        event.app.invalidate()

    return PromptSession(
        message=lambda: ANSI(_prompt_prefix(session)),
        key_bindings=bindings,
    )


def _handle_slash_plan(query: str, *, session: Session, settings, client) -> bool:
    if query.strip().lower() != "/plan":
        return False
    session.metadata[_MODE_METADATA_KEY] = "plan"
    console.print("[green]已切换到 plan 模式。[/] 接下来输入需求，我会先生成计划，不会直接执行。\n")
    return True


def _handle_slash_clear_plan(query: str, *, session: Session) -> bool:
    if query.strip().lower() != "/clear-plan":
        return False
    session.metadata.pop(_PLAN_METADATA_KEY, None)
    session.metadata.pop(_PLAN_STATUS_METADATA_KEY, None)
    session.metadata[_MODE_METADATA_KEY] = "build"
    console.print("[dim]已清空当前计划。[/]\n")
    return True


def _handle_slash_build(query: str, *, session: Session) -> bool:
    raw = query.strip().lower()
    if raw != "/build":
        return False
    if session.metadata.get(_PLAN_STATUS_METADATA_KEY) == "draft":
        session.metadata[_PLAN_STATUS_METADATA_KEY] = "approved"
    session.metadata[_MODE_METADATA_KEY] = "build"
    if session.metadata.get(_PLAN_STATUS_METADATA_KEY) == "approved":
        console.print("[green]已切换到 build 模式，并批准当前计划。[/]\n")
    else:
        console.print("[green]已切换到 build 模式。[/]\n")
    return True


def _approved_plan_prompt(session: Session) -> str:
    raw = session.metadata.get(_PLAN_METADATA_KEY)
    status = session.metadata.get(_PLAN_STATUS_METADATA_KEY)
    if status not in {"approved", "consumed"} or not isinstance(raw, dict):
        return ""
    try:
        plan = AgentPlan.model_validate(raw)
    except Exception:
        return ""
    return format_plan_for_system(plan).replace("## Current Plan", "## Approved Plan", 1) + "\nThe user has reviewed and approved this plan. Use it as the execution guide."


def _render_plan_for_user(plan: AgentPlan) -> Panel:
    lines = [f"[bold]目标[/] {plan.goal}", "", "[bold]步骤[/]"]
    for step in plan.steps:
        lines.append(f"{step.index}. {step.description}")
        lines.append(f"   [dim]预期结果：{step.expected_outcome}[/]")
    if plan.risk_notes:
        lines.append("")
        lines.append("[bold]风险提示[/]")
        for note in plan.risk_notes:
            lines.append(f"- {note}")
    return Panel(Text.from_markup("\n".join(lines)), title="[bold bright_cyan]Plan[/]", border_style="cyan", padding=(1, 2))


def _current_plan_index(session: Session) -> int:
    try:
        raw = int(session.metadata.get("current_plan_step_index", 1))
    except Exception:
        return 1
    return max(1, raw)


def _active_step_prompt(session: Session) -> str:
    raw = session.metadata.get(_PLAN_METADATA_KEY)
    status = session.metadata.get(_PLAN_STATUS_METADATA_KEY)
    if status not in {"approved", "consumed"} or not isinstance(raw, dict):
        return ""
    try:
        plan = AgentPlan.model_validate(raw)
    except Exception:
        return ""
    if not plan.steps:
        return ""
    current_index = _current_plan_index(session)
    target = plan.steps[0]
    for step in plan.steps:
        if step.index >= current_index:
            target = step
            break
    lines = [
        "## Current active step",
        "",
        f"- Step {target.index}/{len(plan.steps)}: {target.description}",
        f"- Step type: {classify_step_type(target)}",
        f"- Expected outcome: {target.expected_outcome}",
    ]
    if target.target_files:
        lines.append(f"- Target files: {', '.join(target.target_files)}")
        lines.append("- Focus first on these files if they exist in the current workspace.")
    if target.done_when:
        lines.append(f"- Done when: {target.done_when}")
    if target.verification_hint:
        lines.append(f"- Verification hint: {target.verification_hint}")
    lines.append("")
    lines.append("Focus on this step next. Read the necessary related files once, then move into editing or verification. Do not keep re-reading the same context if you already have enough information to act.")
    return "\n".join(lines)


def _advance_plan_if_useful_progress(session: Session, history: list[dict], *, workspace: Path | None = None) -> None:
    status = session.metadata.get(_PLAN_STATUS_METADATA_KEY)
    if status not in {"approved", "consumed"}:
        return
    raw = session.metadata.get(_PLAN_METADATA_KEY)
    if not isinstance(raw, dict):
        return
    try:
        plan = AgentPlan.model_validate(raw)
    except Exception:
        return
    if not plan.steps:
        return
    if len(history) < 2:
        return
    current = _current_plan_index(session)
    active = next((step for step in plan.steps if step.index >= current), plan.steps[-1])

    recent_tools = _recent_tool_names(history)
    touched_files = _recent_touched_files(history)

    from mybot.planning.progress import judge_step_completion
    completion = judge_step_completion(
        step=active,
        workspace=workspace,
        recent_tool_names=recent_tools,
        recent_touched_files=touched_files,
    )
    if completion == "completed":
        session.metadata["current_plan_step_index"] = current + 1


def _recent_tool_names(history: list[dict], *, tail: int = 3) -> list[str]:
    names: list[str] = []
    for message in history[-tail:]:
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                name = block.get("name")
                if isinstance(name, str):
                    names.append(name)
    return names


def _recent_touched_files(history: list[dict], *, tail: int = 3) -> set[str]:
    """Extract file paths touched by write_file/replace_in_file/apply_patch in recent history."""
    files: set[str] = set()
    for message in history[-tail:]:
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            name = block.get("name")
            tool_input = block.get("input") or {}
            if name in ("write_file", "replace_in_file"):
                path = str(tool_input.get("path", "")).strip().lower()
                if path:
                    files.add(path)
            elif name == "apply_patch":
                files.add("apply_patch")
    return files


def _replan_current_plan(*, session: Session, settings, client, history: list[dict]) -> None:
    status = session.metadata.get(_PLAN_STATUS_METADATA_KEY)
    if status not in {"approved", "consumed"}:
        return
    raw = session.metadata.get(_PLAN_METADATA_KEY)
    if not isinstance(raw, dict):
        return
    try:
        current_plan = AgentPlan.model_validate(raw)
    except Exception:
        return
    if not current_plan.steps:
        return
    replan_count = int(session.metadata.get("current_plan_replan_count", 0))
    if replan_count >= 1:
        return
    recent_tools = _recent_tool_names(history)
    progress_summary = (
        f"Recent tools: {', '.join(recent_tools) if recent_tools else 'none'}\n"
        f"Current step index: {_current_plan_index(session)}\n"
        "The agent has not advanced the current step enough. Prefer a tighter, step-focused revision."
    )
    try:
        revised = replan(
            client,
            model_id=settings.model_id,
            user_goal=current_plan.goal,
            current_plan=current_plan,
            progress_summary=progress_summary,
        )
    except Exception:
        return
    session.metadata[_PLAN_METADATA_KEY] = revised.model_dump(mode="json")
    session.metadata[_PLAN_STATUS_METADATA_KEY] = "approved"
    session.metadata["current_plan_step_index"] = 1
    session.metadata["current_plan_replan_count"] = replan_count + 1
    session.metadata["current_plan_same_step_count"] = 0


def _last_real_user_message(session: Session) -> str | None:

    for msg in reversed(session.messages):
        if msg.get("role") != "user":
            continue
        content = msg.get("content")
        if isinstance(content, str) and content.strip() and not content.strip().startswith("/"):
            return content.strip()
    return None


def _maybe_generate_plan_in_plan_mode(*, query: str, session: Session, settings, client) -> bool:
    if _current_mode(session) != "plan":
        return False
    thinking = console.status(
        "[dim]mybot is thinking...[/dim]",
        spinner="dots",
    )
    thinking.start()
    first_chunk_seen = False

    def _on_text(chunk: str) -> None:
        nonlocal first_chunk_seen
        if not first_chunk_seen and chunk.strip():
            thinking.stop()
            first_chunk_seen = True
            console.print("[bold bright_magenta]Assistant[/] [dim]›[/] ", end="")
        console.print(chunk, end="", highlight=False, soft_wrap=True)

    try:
        policy = classify_intent(query, client=client, model_id=settings.model_id)
        plan_text = create_plan_text(
            client,
            model_id=settings.model_id,
            user_goal=query,
            policy=policy,
            workspace_hint=str(settings.workdir),
            on_text=_on_text,
        )
        if first_chunk_seen:
            console.print()
        plan = parse_plan_text(
            client,
            model_id=settings.model_id,
            plan_text=plan_text,
        )
    except Exception as exc:
        if not first_chunk_seen:
            thinking.stop()
        console.print(f"[red]Plan failed:[/] {exc}\n")
        return True
    finally:
        if not first_chunk_seen:
            thinking.stop()
    session.metadata[_PLAN_METADATA_KEY] = plan.model_dump(mode="json")
    session.metadata[_PLAN_STATUS_METADATA_KEY] = "draft"
    console.print("\n[dim]计划已保存为 draft。若认可，请按[/] [bold]Tab[/] [dim]或输入[/] [bold]/build[/] [dim]切回执行模式。[/]\n")
    return True
