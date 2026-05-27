from __future__ import annotations

from pathlib import Path
import re
from typing import Callable, Any

from rich.console import Console

from mybot.app.config import Settings, system_prompt
from mybot.llm.adapter import LLMClient
from mybot.llm.model_ref import model_ref_from_settings
from mybot.runtime.agent import agent_loop
from mybot.runtime.agent_tools import ToolEvent
from mybot.runtime.token_tracker import TokenTracker
from mybot.sessions import Session
from mybot.tools.definitions import ToolHandlers
from mybot.workflow.models import (
    PendingConfirmation,
    SkillDraft,
    WorkflowEvent,
    WorkflowRun,
    WorkflowStage,
    downstream_stages,
    next_stage,
    now_ts,
)
from mybot.workflow.skills import looks_like_reusable_pattern, match_skills
from mybot.workflow.stages import build_stage_artifact
from mybot.workflow.store import (
    append_event,
    clear_pending_confirmation,
    clear_run,
    load_pending_confirmation,
    load_run,
    load_skill_draft,
    persist_artifact_file,
    persist_event_file,
    persist_run_files,
    save_pending_confirmation,
    save_run,
    save_skill_draft,
    clear_skill_draft,
)


class WorkflowError(RuntimeError):
    pass


class WorkflowOrchestrator:
    def __init__(
        self,
        *,
        workdir: Path,
        client: LLMClient | None = None,
        model_id: str | None = None,
        settings: Settings | None = None,
        tool_handlers: ToolHandlers | None = None,
        tools: list | None = None,
        console: Console | None = None,
        tracker: TokenTracker | None = None,
    ) -> None:
        self.workdir = workdir
        self.client = client
        self.model_id = model_id
        self.settings = settings
        self.tool_handlers = tool_handlers
        self.tools = tools
        self.console = console
        self.tracker = tracker

    def start(self, session: Session, goal: str) -> WorkflowRun:
        match = match_skills(self.workdir, goal)
        run = WorkflowRun.create(goal, matched_skills=match.names)
        self._save_run(session, run)
        self._append_event(session, WorkflowEvent(run_id=run.run_id, type="run.created", payload={"goal": goal}))
        self._append_event(
            session,
            WorkflowEvent(
                run_id=run.run_id,
                type="skill.matched",
                payload={"skills": [skill.__dict__ | {"path": str(skill.path) if skill.path else None} for skill in match.skills]},
            ),
        )
        if match.only_base_skill and looks_like_reusable_pattern(goal):
            save_pending_confirmation(session, PendingConfirmation(type="skill_suggestion", run_id=run.run_id))
            self._append_event(session, WorkflowEvent(run_id=run.run_id, type="skill.suggestion_created", payload={"goal": goal}))
            return run
        return self.run_current_stage(session)

    def run_current_stage(self, session: Session) -> WorkflowRun:
        run = self._require_run(session)
        stage = run.current_stage
        state = run.stages[stage]
        state.status = "running"
        state.stale_reason = None
        run.status = "running"
        run.updated_at = now_ts()
        self._save_run(session, run)
        self._append_event(session, WorkflowEvent(run_id=run.run_id, stage=stage, type="stage.started"))

        if stage in {"code", "test"} and self._can_run_agent_stage():
            state.output = self._run_agent_stage(session, run, stage)
        else:
            state.output = build_stage_artifact(run, stage, client=self.client, model_id=self.model_id)
        state.status = "waiting_human"
        run.status = "waiting_human"
        run.updated_at = now_ts()
        self._save_run(session, run)
        persist_artifact_file(self.workdir, run.run_id, stage, state.output)
        save_pending_confirmation(session, PendingConfirmation(type="workflow_stage", run_id=run.run_id, stage=stage))
        self._append_event(session, WorkflowEvent(run_id=run.run_id, stage=stage, type="stage.output_proposed", payload=state.output))
        return run

    def ok(self, session: Session) -> WorkflowRun:
        pending = load_pending_confirmation(session)
        if pending is not None and pending.type == "skill_suggestion":
            run = self._require_run(session)
            draft = self._create_skill_draft(run.goal)
            save_skill_draft(session, draft)
            save_pending_confirmation(session, PendingConfirmation(type="skill_draft", run_id=run.run_id))
            self._append_event(session, WorkflowEvent(run_id=run.run_id, type="skill.draft_created", payload={"name": draft.name}))
            return run
        if pending is not None and pending.type == "skill_draft":
            run = self._require_run(session)
            draft = load_skill_draft(session)
            if draft is None:
                raise WorkflowError("no pending skill draft")
            self._write_skill_draft(draft)
            clear_skill_draft(session)
            clear_pending_confirmation(session)
            self._append_event(session, WorkflowEvent(run_id=run.run_id, type="skill.approved", payload={"name": draft.name}))
            refreshed = match_skills(self.workdir, run.goal)
            run.matched_skills = refreshed.names
            run.current_stage = "clarify"
            self._save_run(session, run)
            return self.replay(session, "clarify")
        if pending is not None and pending.type != "workflow_stage":
            raise WorkflowError(f"unsupported pending confirmation: {pending.type}")
        run = self._require_run(session)
        stage = run.current_stage
        state = run.stages[stage]
        if state.status != "waiting_human":
            raise WorkflowError(f"cannot approve stage {stage} with status {state.status}")
        state.status = "completed"
        state.approved_at = now_ts()
        run.updated_at = now_ts()
        self._append_event(session, WorkflowEvent(run_id=run.run_id, stage=stage, type="stage.approved"))
        self._append_event(session, WorkflowEvent(run_id=run.run_id, stage=stage, type="stage.completed"))
        nxt = next_stage(stage)
        if nxt is None:
            run.status = "completed"
            clear_pending_confirmation(session)
            self._append_event(session, WorkflowEvent(run_id=run.run_id, type="run.completed"))
            self._save_run(session, run)
            return run
        run.current_stage = nxt
        run.stages[nxt].status = "pending"
        self._save_run(session, run)
        clear_pending_confirmation(session)
        return self.run_current_stage(session)

    def change(self, session: Session, instruction: str) -> WorkflowRun:
        pending = load_pending_confirmation(session)
        if pending is not None and pending.type == "skill_suggestion":
            clear_pending_confirmation(session)
            self._append_event(session, WorkflowEvent(run_id=pending.run_id or "", type="skill.suggestion_cancelled", payload={"instruction": instruction}))
            return self.run_current_stage(session)
        if pending is not None and pending.type == "skill_draft":
            run = self._require_run(session)
            draft = load_skill_draft(session)
            if draft is None:
                raise WorkflowError("no pending skill draft")
            draft.content = draft.content.rstrip() + f"\n\n## Human Revision Guidance\n\n- {instruction}\n"
            draft.updated_at = now_ts()
            save_skill_draft(session, draft)
            self._append_event(session, WorkflowEvent(run_id=run.run_id, type="skill.draft_revised", payload={"instruction": instruction}))
            return run
        run = self._require_run(session)
        stage = run.current_stage
        state = run.stages[stage]
        state.revised_at = now_ts()
        state.output = {**state.output, "revision_instruction": instruction}
        self._append_event(session, WorkflowEvent(run_id=run.run_id, stage=stage, type="stage.revised", payload={"instruction": instruction}))
        self._mark_downstream_stale(session, run, stage, reason=f"upstream {stage} revised")
        self._save_run(session, run)
        clear_pending_confirmation(session)
        return self.run_current_stage(session)

    def replay(self, session: Session, stage: WorkflowStage) -> WorkflowRun:
        run = self._require_run(session)
        self._mark_stage_and_downstream_stale(session, run, stage, reason=f"replay from {stage}")
        run.current_stage = stage
        run.updated_at = now_ts()
        self._save_run(session, run)
        clear_pending_confirmation(session)
        self._append_event(session, WorkflowEvent(run_id=run.run_id, stage=stage, type="stage.replayed"))
        return self.run_current_stage(session)

    def cancel(self, session: Session) -> WorkflowRun | None:
        run = load_run(session)
        pending = load_pending_confirmation(session)
        if pending is not None and pending.type == "skill_draft" and run is not None:
            clear_skill_draft(session)
            clear_pending_confirmation(session)
            self._append_event(session, WorkflowEvent(run_id=run.run_id, type="skill.draft_cancelled"))
            return self.run_current_stage(session)
        if run is None:
            clear_pending_confirmation(session)
            return None
        stage = run.current_stage
        run.status = "cancelled"
        run.stages[stage].status = "cancelled"
        run.updated_at = now_ts()
        self._append_event(session, WorkflowEvent(run_id=run.run_id, stage=stage, type="stage.cancelled"))
        self._append_event(session, WorkflowEvent(run_id=run.run_id, type="run.cancelled", payload={"pending_type": pending.type if pending else None}))
        self._save_run(session, run)
        clear_run(session)
        return run

    def interrupt(self, session: Session) -> WorkflowRun | None:
        run = load_run(session)
        if run is None:
            return None
        stage = run.current_stage
        state = run.stages[stage]
        state.status = "interrupted"
        state.interrupted_at = now_ts()
        run.status = "interrupted"
        run.updated_at = now_ts()
        self._save_run(session, run)
        self._append_event(session, WorkflowEvent(run_id=run.run_id, stage=stage, type="stage.interrupted"))
        return run

    def _mark_downstream_stale(self, session: Session, run: WorkflowRun, stage: WorkflowStage, *, reason: str) -> None:
        for downstream in downstream_stages(stage):
            state = run.stages[downstream]
            state.status = "stale"
            state.stale_reason = reason
            self._append_event(session, WorkflowEvent(run_id=run.run_id, stage=downstream, type="stage.marked_stale", payload={"reason": reason}))

    def _mark_stage_and_downstream_stale(self, session: Session, run: WorkflowRun, stage: WorkflowStage, *, reason: str) -> None:
        for target in downstream_stages(stage, include_self=True):
            state = run.stages[target]
            state.status = "stale"
            state.stale_reason = reason
            self._append_event(session, WorkflowEvent(run_id=run.run_id, stage=target, type="stage.marked_stale", payload={"reason": reason}))

    def _require_run(self, session: Session) -> WorkflowRun:
        run = load_run(session)
        if run is None:
            raise WorkflowError("no active workflow")
        return run

    def _can_run_agent_stage(self) -> bool:
        return bool(self.settings is not None and self.client is not None and self.tool_handlers is not None and self.tools is not None)

    def _run_agent_stage(self, session: Session, run: WorkflowRun, stage: WorkflowStage) -> dict[str, Any]:
        assert self.settings is not None
        assert self.client is not None
        assert self.tool_handlers is not None
        assert self.tools is not None
        prompt = _stage_user_prompt(run, stage)
        session.messages.append({"role": "user", "content": prompt, "model": model_ref_from_settings(self.settings).to_dict()})
        start_index = len(session.messages)
        start_requests = self.tracker.request_count if self.tracker is not None else 0
        try:
            agent_loop(
                session,
                settings=self.settings,
                client=self.client,
                system=f"{system_prompt(self.settings, mcp_tools=[])}\n\n{_stage_system_prompt(run, stage)}",
                tool_handlers=self.tool_handlers,
                tools=self.tools,
                console=self.console,
                tracker=self.tracker,
                tool_event_callback=self._tool_event_callback(session, run, stage),
            )
        except Exception as exc:
            self._append_event(session, WorkflowEvent(run_id=run.run_id, stage=stage, type="stage.failed", payload={"error": f"{type(exc).__name__}: {exc}"}))
            return build_stage_artifact(run, stage, client=None, model_id=None) | {"unresolved_items": [f"agent stage failed: {type(exc).__name__}: {exc}"]}
        usage_delta = None
        if self.tracker is not None:
            usage_delta = {"request_count": self.tracker.request_count - start_requests}
            self._append_event(session, WorkflowEvent(run_id=run.run_id, stage=stage, type="llm.usage_recorded", payload=usage_delta))
        answer = _last_assistant_text(session.messages[start_index:])
        if stage == "code":
            return {
                "changed_files": [],
                "diff_summary": [answer] if answer else [],
                "unresolved_items": [],
                "matched_skills": list(run.matched_skills),
                "usage": usage_delta,
            }
        return {
            "commands": [],
            "results": [answer] if answer else [],
            "failures": [],
            "classification": "unavailable",
            "matched_skills": list(run.matched_skills),
            "usage": usage_delta,
        }

    def _tool_event_callback(self, session: Session, run: WorkflowRun, stage: WorkflowStage) -> Callable[[ToolEvent], None]:
        def _callback(event: ToolEvent) -> None:
            self._append_event(
                session,
                WorkflowEvent(
                    run_id=run.run_id,
                    stage=stage,
                    type=f"tool.{event.phase}",
                    payload={
                        "tool_name": event.tool_name,
                        "tool_input": event.tool_input,
                        "status": event.status,
                        "duration_ms": event.duration_ms,
                        "error_message": event.error_message,
                    },
                ),
            )

        return _callback

    def _save_run(self, session: Session, run: WorkflowRun) -> None:
        save_run(session, run)
        persist_run_files(self.workdir, run)

    def _append_event(self, session: Session, event: WorkflowEvent) -> None:
        append_event(session, event)
        persist_event_file(self.workdir, event)

    def _create_skill_draft(self, requirement: str) -> SkillDraft:
        slug = _slugify(requirement)
        name = f"pattern-{slug}"
        keywords = _keyword_lines(requirement)
        content = f"""---
name: {name}
description: Reusable pattern skill drafted from workflow requirement.
match:
  keywords:
{keywords}
  patterns:
    - workflow_pattern
  domains:
    - workspace
priority: 50
---

# {name}

## Purpose

用于沉淀当前需求背后的可复用模式，而不是绑定一次性功能实现。

## Clarify Guidance

- 确认用户可见行为和验收标准。
- 确认是否涉及持久化、权限、排序、状态流转或跨模块影响。
- 确认哪些范围明确不做。

## Plan Guidance

- 识别受影响的前端、后端、数据模型、测试和配置边界。
- 将最小可交付范围和后续扩展范围分开。
- 明确验证策略。

## Locate Guidance

- 优先定位已有同类实现。
- 优先定位真实入口、数据边界和测试位置。

## Code Guidance

- 按已批准方案做最小正确修改。
- 不绕过后端权限或持久化约束。
- 不扩大到未确认范围。

## Test Guidance

- 优先运行与变更相关的测试、lint 或 build。
- 分类失败原因：本次变更、环境问题或现有问题。

## Submit Guidance

- 提测说明包含需求、实现摘要、验证结果、风险和不包含范围。
"""
        return SkillDraft(name=name, description="Reusable pattern skill drafted from workflow requirement.", content=content, source_requirement=requirement)

    def _write_skill_draft(self, draft: SkillDraft) -> None:
        skill_dir = self.workdir / "skills" / draft.name
        skill_dir.mkdir(parents=True, exist_ok=True)
        (skill_dir / "SKILL.md").write_text(draft.content.rstrip() + "\n", encoding="utf-8")


def _slugify(text: str) -> str:
    ascii_words = re.findall(r"[a-zA-Z0-9]+", text.lower())
    if ascii_words:
        return "-".join(ascii_words[:4])[:48]
    return "custom-pattern"


def _keyword_lines(text: str) -> str:
    terms: list[str] = []
    for token in re.findall(r"[\u4e00-\u9fff]{2,}|[a-zA-Z0-9]+", text):
        if token not in terms:
            terms.append(token)
        if len(terms) >= 5:
            break
    if not terms:
        terms = ["custom-pattern"]
    return "\n".join(f"    - {term}" for term in terms)


def _stage_system_prompt(run: WorkflowRun, stage: WorkflowStage) -> str:
    if stage == "code":
        action = "Implement only the approved workflow scope. Do not run submit actions, do not commit, push, or create PRs."
    elif stage == "test":
        action = "Run relevant verification for the approved workflow scope. Classify failures. Do not commit, push, or create PRs."
    else:
        action = "Follow the explicit workflow stage."
    return "\n".join(
        [
            f"## Explicit Workflow Stage: {stage}",
            f"Goal: {run.goal}",
            f"Matched skills: {', '.join(run.matched_skills) if run.matched_skills else 'none'}",
            action,
            "When finished, provide a concise stage summary only.",
        ]
    )


def _stage_user_prompt(run: WorkflowRun, stage: WorkflowStage) -> str:
    lines = [
        f"Continue explicit workflow stage: {stage}",
        f"Goal: {run.goal}",
        "Approved/current artifacts:",
    ]
    for name, state in run.stages.items():
        if state.output:
            lines.append(f"- {name}: {state.output}")
    return "\n".join(lines)


def _last_assistant_text(messages: list[dict]) -> str:
    for message in reversed(messages):
        if message.get("role") != "assistant":
            continue
        content = message.get("content")
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, list):
            parts = []
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    parts.append(str(block.get("text") or ""))
            return "\n".join(part.strip() for part in parts if part.strip()).strip()
    return ""
