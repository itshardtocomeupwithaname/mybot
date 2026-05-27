from __future__ import annotations

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from mybot.sessions import Session
from mybot.workflow.models import STAGE_ORDER, WorkflowRun, WorkflowStage
from mybot.workflow.orchestrator import WorkflowError, WorkflowOrchestrator
from mybot.workflow.store import load_pending_confirmation, load_run
from mybot.workflow.store import load_skill_draft


def _workflow_summary(run: WorkflowRun) -> str:
    state = run.stages[run.current_stage]
    lines = [
        f"run_id: {run.run_id}",
        f"goal: {run.goal}",
        f"status: {run.status}",
        f"current_stage: {run.current_stage}",
        f"stage_status: {state.status}",
    ]
    if run.matched_skills:
        lines.append(f"matched_skills: {', '.join(run.matched_skills)}")
    stale = [stage for stage in STAGE_ORDER if run.stages[stage].status == "stale"]
    if stale:
        lines.append(f"stale: {', '.join(stale)}")
    return "\n".join(lines)


def render_workflow_status(session: Session) -> str:
    run = load_run(session)
    if run is None:
        return "workflow: none"
    pending = load_pending_confirmation(session)
    lines = ["workflow:", _workflow_summary(run)]
    if pending is not None:
        lines.append(f"pending_confirmation: {pending.type}")
    return "\n".join(lines)


def _print_run(console: Console, run: WorkflowRun, *, title: str = "Workflow") -> None:
    console.print(Panel(_workflow_summary(run), title=title, border_style="cyan"))
    state = run.stages[run.current_stage]
    if state.output:
        console.print(Markdown(_format_artifact_markdown(run.current_stage, state.output)))
    console.print("[dim]Use /ok to approve, /change <意见> to revise, /replay <stage> to replay, or /cancel to cancel.[/]\n")


def _format_artifact_markdown(stage: WorkflowStage, output: dict) -> str:
    title = stage.replace("_", " ").title()
    lines = [f"## {title} Artifact", ""]
    for key, value in output.items():
        lines.append(f"### {_humanize_key(key)}")
        lines.extend(_format_value(value))
        lines.append("")
    return "\n".join(lines).rstrip()


def _format_value(value) -> list[str]:
    if isinstance(value, list):
        if not value:
            return ["- none"]
        lines: list[str] = []
        for item in value:
            if isinstance(item, dict):
                summary = _summarize_dict(item)
                lines.append(f"- {summary}")
            else:
                lines.append(f"- {item}")
        return lines
    if isinstance(value, dict):
        if not value:
            return ["none"]
        return _format_dict(value)
    if value is None or value == "":
        return ["none"]
    return [str(value)]


def _format_dict(value: dict, *, indent: int = 0) -> list[str]:
    lines: list[str] = []
    prefix = "  " * indent
    for key, item in value.items():
        label = _humanize_key(str(key))
        if isinstance(item, dict):
            lines.append(f"{prefix}- **{label}**:")
            lines.extend(_format_dict(item, indent=indent + 1))
        elif isinstance(item, list):
            if not item:
                lines.append(f"{prefix}- **{label}**: none")
            else:
                lines.append(f"{prefix}- **{label}**:")
                for child in item:
                    lines.append(f"{prefix}  - {_summarize_value(child)}")
        else:
            lines.append(f"{prefix}- **{label}**: {item}")
    return lines


def _summarize_dict(value: dict) -> str:
    parts = []
    for key, item in value.items():
        parts.append(f"{_humanize_key(str(key))}: {_summarize_value(item)}")
    return "; ".join(parts) if parts else "{}"


def _summarize_value(value) -> str:
    if isinstance(value, dict):
        return _summarize_dict(value)
    if isinstance(value, list):
        return ", ".join(str(item) for item in value) if value else "none"
    return str(value)


def _humanize_key(key: str) -> str:
    return key.replace("_", " ").strip().title()


def _print_skill_draft(console: Console, session: Session) -> bool:
    draft = load_skill_draft(session)
    if draft is None:
        return False
    console.print(Panel(draft.content, title=f"Skill Draft: {draft.name}", border_style="yellow"))
    console.print("[dim]Use /ok to save this Skill, /change <意见> to revise the draft, or /cancel to discard it.[/]\n")
    return True


def _run_with_status(console: Console, message: str, fn):
    with console.status(f"[dim]{message}[/dim]", spinner="dots"):
        return fn()


def handle_workflow_command(
    query: str,
    *,
    session: Session,
    workdir,
    console: Console,
    client=None,
    model_id: str | None = None,
    settings=None,
    tool_handlers=None,
    tools=None,
    tracker=None,
) -> bool:
    stripped = query.strip()
    lower = stripped.lower()
    orchestrator = WorkflowOrchestrator(
        workdir=workdir,
        client=client,
        model_id=model_id,
        settings=settings,
        tool_handlers=tool_handlers,
        tools=tools,
        console=console,
        tracker=tracker,
    )

    if lower.startswith("/workflow"):
        goal = stripped[len("/workflow") :].strip()
        if not goal:
            console.print("[red]Usage:[/] /workflow <需求>\n")
            return True
        try:
            run = _run_with_status(console, "正在启动 workflow 并生成 clarify artifact...", lambda: orchestrator.start(session, goal))
        except WorkflowError as exc:
            console.print(f"[red]Workflow error:[/] {exc}\n")
            return True
        pending = load_pending_confirmation(session)
        if pending is not None and pending.type == "skill_suggestion":
            console.print(
                Panel(
                    "未找到专用 Pattern Skill，但该需求可能值得沉淀为可复用模式。\n"
                    "当前 MVP 将 /ok 解释为继续通用 workflow，/change <意见> 解释为跳过 Skill 建议并继续。",
                    title="Skill Suggestion",
                    border_style="yellow",
                )
            )
            console.print("[dim]Use /ok to continue the workflow, /change <意见> to skip with a note, or /cancel to cancel.[/]\n")
            return True
        _print_run(console, run, title="Workflow Started")
        return True

    if lower == "/ok":
        try:
            pending = load_pending_confirmation(session)
            if pending is not None and pending.type == "skill_suggestion":
                message = "正在生成 Skill 草案..."
            elif pending is not None and pending.type == "skill_draft":
                message = "正在保存 Skill 并重放 clarify artifact..."
            else:
                message = "正在确认当前阶段并生成下一阶段 artifact..."
            run = _run_with_status(console, message, lambda: orchestrator.ok(session))
        except WorkflowError as exc:
            console.print(f"[red]Workflow error:[/] {exc}\n")
            return True
        if _print_skill_draft(console, session):
            return True
        _print_run(console, run, title="Workflow Updated")
        return True

    if lower.startswith("/change"):
        instruction = stripped[len("/change") :].strip()
        if not instruction:
            console.print("[red]Usage:[/] /change <修改意见>\n")
            return True
        try:
            run = _run_with_status(console, "正在应用修改并重新生成当前阶段 artifact...", lambda: orchestrator.change(session, instruction))
        except WorkflowError as exc:
            console.print(f"[red]Workflow error:[/] {exc}\n")
            return True
        if _print_skill_draft(console, session):
            return True
        _print_run(console, run, title="Workflow Revised")
        return True

    if lower.startswith("/replay"):
        raw_stage = stripped[len("/replay") :].strip().lower()
        if raw_stage not in STAGE_ORDER:
            console.print("[red]Usage:[/] /replay <clarify|plan|code|test|submit>\n")
            return True
        try:
            run = _run_with_status(console, f"正在从 {raw_stage} 阶段重放并生成 artifact...", lambda: orchestrator.replay(session, raw_stage))  # type: ignore[arg-type]
        except WorkflowError as exc:
            console.print(f"[red]Workflow error:[/] {exc}\n")
            return True
        _print_run(console, run, title="Workflow Replayed")
        return True

    if lower == "/cancel":
        run = orchestrator.cancel(session)
        if run is None:
            console.print("[dim]No active workflow to cancel.[/]\n")
        else:
            console.print(f"[green]Cancelled workflow[/] {run.run_id}\n")
        return True

    return False
