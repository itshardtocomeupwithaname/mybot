from __future__ import annotations

import time
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field


WorkflowStage = Literal["clarify", "plan", "code", "test", "submit"]
StageStatus = Literal[
    "pending",
    "running",
    "waiting_human",
    "approved",
    "completed",
    "interrupted",
    "failed",
    "stale",
    "cancelled",
]
RunStatus = Literal[
    "draft",
    "running",
    "waiting_human",
    "interrupted",
    "completed",
    "failed",
    "cancelled",
]
ConfirmationType = Literal["workflow_stage", "skill_suggestion", "skill_draft"]


STAGE_ORDER: list[WorkflowStage] = ["clarify", "plan", "code", "test", "submit"]


def now_ts() -> float:
    return time.time()


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class StageState(BaseModel):
    stage: WorkflowStage
    status: StageStatus = "pending"
    output: dict[str, Any] = Field(default_factory=dict)
    approved_at: float | None = None
    revised_at: float | None = None
    interrupted_at: float | None = None
    stale_reason: str | None = None


class WorkflowRun(BaseModel):
    run_id: str
    goal: str
    current_stage: WorkflowStage = "clarify"
    status: RunStatus = "draft"
    stages: dict[WorkflowStage, StageState]
    matched_skills: list[str] = Field(default_factory=list)
    created_at: float = Field(default_factory=now_ts)
    updated_at: float = Field(default_factory=now_ts)

    @classmethod
    def create(cls, goal: str, *, matched_skills: list[str] | None = None) -> "WorkflowRun":
        stages = {stage: StageState(stage=stage) for stage in STAGE_ORDER}
        return cls(
            run_id=new_id("wf"),
            goal=goal,
            current_stage="clarify",
            status="draft",
            stages=stages,
            matched_skills=matched_skills or [],
        )


class WorkflowEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: new_id("evt"))
    run_id: str
    stage: WorkflowStage | None = None
    type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: float = Field(default_factory=now_ts)


class PendingConfirmation(BaseModel):
    type: ConfirmationType
    run_id: str | None = None
    stage: WorkflowStage | None = None
    status: str = "waiting_human"


class SkillDraft(BaseModel):
    draft_id: str = Field(default_factory=lambda: new_id("skilldraft"))
    name: str
    description: str
    content: str
    source_requirement: str
    status: Literal["drafting", "waiting_human", "interrupted", "cancelled", "approved"] = "waiting_human"
    created_at: float = Field(default_factory=now_ts)
    updated_at: float = Field(default_factory=now_ts)


def downstream_stages(stage: WorkflowStage, *, include_self: bool = False) -> list[WorkflowStage]:
    idx = STAGE_ORDER.index(stage)
    start = idx if include_self else idx + 1
    return STAGE_ORDER[start:]


def next_stage(stage: WorkflowStage) -> WorkflowStage | None:
    idx = STAGE_ORDER.index(stage)
    if idx + 1 >= len(STAGE_ORDER):
        return None
    return STAGE_ORDER[idx + 1]
