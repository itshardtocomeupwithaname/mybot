from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mybot.sessions import Session
from mybot.workflow.models import PendingConfirmation, SkillDraft, WorkflowEvent, WorkflowRun, WorkflowStage

WORKFLOW_KEY = "workflow"
WORKFLOW_EVENTS_KEY = "workflow_events"
PENDING_CONFIRMATION_KEY = "pending_confirmation"
PENDING_SKILL_DRAFT_KEY = "pending_skill_draft"


def load_run(session: Session) -> WorkflowRun | None:
    raw = session.metadata.get(WORKFLOW_KEY)
    if not isinstance(raw, dict):
        return None
    try:
        return WorkflowRun.model_validate(raw)
    except Exception:
        return None


def save_run(session: Session, run: WorkflowRun) -> None:
    session.metadata[WORKFLOW_KEY] = run.model_dump(mode="json")


def clear_run(session: Session) -> None:
    session.metadata.pop(WORKFLOW_KEY, None)
    session.metadata.pop(PENDING_CONFIRMATION_KEY, None)


def append_event(session: Session, event: WorkflowEvent) -> None:
    raw = session.metadata.get(WORKFLOW_EVENTS_KEY)
    events = raw if isinstance(raw, list) else []
    events.append(event.model_dump(mode="json"))
    session.metadata[WORKFLOW_EVENTS_KEY] = events


def run_dir(workdir: Path, run_id: str) -> Path:
    return workdir / "runs" / run_id


def persist_run_files(workdir: Path, run: WorkflowRun) -> None:
    root = run_dir(workdir, run.run_id)
    root.mkdir(parents=True, exist_ok=True)
    _write_json(root / "workflow.json", run.model_dump(mode="json"))


def persist_event_file(workdir: Path, event: WorkflowEvent) -> None:
    root = run_dir(workdir, event.run_id)
    root.mkdir(parents=True, exist_ok=True)
    path = root / "events.jsonl"
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event.model_dump(mode="json"), ensure_ascii=False) + "\n")


def persist_artifact_file(workdir: Path, run_id: str, stage: WorkflowStage, artifact: dict[str, Any]) -> None:
    artifacts = run_dir(workdir, run_id) / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    _write_json(artifacts / f"{stage}.json", artifact)


def _write_json(path: Path, value: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def list_events(session: Session) -> list[WorkflowEvent]:
    raw = session.metadata.get(WORKFLOW_EVENTS_KEY)
    if not isinstance(raw, list):
        return []
    out: list[WorkflowEvent] = []
    for item in raw:
        if isinstance(item, dict):
            try:
                out.append(WorkflowEvent.model_validate(item))
            except Exception:
                continue
    return out


def load_pending_confirmation(session: Session) -> PendingConfirmation | None:
    raw = session.metadata.get(PENDING_CONFIRMATION_KEY)
    if not isinstance(raw, dict):
        return None
    try:
        return PendingConfirmation.model_validate(raw)
    except Exception:
        return None


def save_pending_confirmation(session: Session, pending: PendingConfirmation) -> None:
    session.metadata[PENDING_CONFIRMATION_KEY] = pending.model_dump(mode="json")


def clear_pending_confirmation(session: Session) -> None:
    session.metadata.pop(PENDING_CONFIRMATION_KEY, None)


def load_skill_draft(session: Session) -> SkillDraft | None:
    raw = session.metadata.get(PENDING_SKILL_DRAFT_KEY)
    if not isinstance(raw, dict):
        return None
    try:
        return SkillDraft.model_validate(raw)
    except Exception:
        return None


def save_skill_draft(session: Session, draft: SkillDraft) -> None:
    session.metadata[PENDING_SKILL_DRAFT_KEY] = draft.model_dump(mode="json")


def clear_skill_draft(session: Session) -> None:
    session.metadata.pop(PENDING_SKILL_DRAFT_KEY, None)
