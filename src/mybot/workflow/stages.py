from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from mybot.llm.adapter import LLMClient
from mybot.planning.structured import create_structured
from mybot.workflow.models import WorkflowRun, WorkflowStage


class ClarifyArtifact(BaseModel):
    requirement_dsl: dict[str, Any] = Field(default_factory=dict)
    questions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    matched_skills: list[str] = Field(default_factory=list)


class PlanArtifact(BaseModel):
    implementation_plan: list[str] = Field(default_factory=list)
    target_modules: list[str] = Field(default_factory=list)
    module_boundaries: list[str] = Field(default_factory=list)
    verification_strategy: list[str] = Field(default_factory=list)
    out_of_scope: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    matched_skills: list[str] = Field(default_factory=list)


class SubmitArtifact(BaseModel):
    files_to_include: list[str] = Field(default_factory=list)
    files_to_exclude: list[str] = Field(default_factory=list)
    commit_message: str = ""
    pr_title: str = ""
    pr_body: str = ""
    known_blockers: list[str] = Field(default_factory=list)
    matched_skills: list[str] = Field(default_factory=list)


def build_placeholder_artifact(run: WorkflowRun, stage: WorkflowStage) -> dict[str, Any]:
    matched_skills = list(run.matched_skills)
    if stage == "clarify":
        return {
            "requirement_dsl": {"goal": run.goal},
            "questions": [],
            "assumptions": [],
            "acceptance_criteria": [],
            "risks": [],
            "matched_skills": matched_skills,
        }
    if stage == "plan":
        return {
            "implementation_plan": ["Confirm scope", "Locate affected modules", "Implement the approved change", "Verify relevant behavior"],
            "target_modules": [],
            "module_boundaries": [],
            "verification_strategy": ["Run the most relevant available checks"],
            "out_of_scope": [],
            "risks": [],
            "matched_skills": matched_skills,
        }
    if stage == "code":
        return {"changed_files": [], "diff_summary": [], "unresolved_items": [], "matched_skills": matched_skills}
    if stage == "test":
        return {
            "commands": [],
            "results": [],
            "failures": [],
            "classification": "unavailable",
            "matched_skills": matched_skills,
        }
    return {
        "files_to_include": [],
        "files_to_exclude": [],
        "commit_message": "",
        "pr_title": "",
        "pr_body": "",
        "known_blockers": [],
        "matched_skills": matched_skills,
    }


def build_stage_artifact(
    run: WorkflowRun,
    stage: WorkflowStage,
    *,
    client: LLMClient | None = None,
    model_id: str | None = None,
) -> dict[str, Any]:
    if client is None or not model_id or stage not in {"clarify", "plan", "submit"}:
        return build_placeholder_artifact(run, stage)
    try:
        if stage == "clarify":
            return _create_clarify_artifact(run, client=client, model_id=model_id)
        if stage == "plan":
            return _create_plan_artifact(run, client=client, model_id=model_id)
        return _create_submit_artifact(run, client=client, model_id=model_id)
    except Exception:
        return build_placeholder_artifact(run, stage)


def _create_clarify_artifact(run: WorkflowRun, *, client: LLMClient, model_id: str) -> dict[str, Any]:
    system = """You produce a clarify-stage artifact for an explicit delivery workflow.
Return reusable, structured requirements. Ask focused questions only when missing information would materially change implementation."""
    artifact = create_structured(
        client,
        model=model_id,
        system=system,
        messages=[{"role": "user", "content": _base_context(run, "clarify")}],
        schema=ClarifyArtifact,
        max_tokens=1200,
        retries=1,
    )
    artifact.matched_skills = list(run.matched_skills)
    return artifact.model_dump(mode="json")


def _create_plan_artifact(run: WorkflowRun, *, client: LLMClient, model_id: str) -> dict[str, Any]:
    system = """You produce a plan-stage artifact for an explicit delivery workflow.
Use the approved clarify artifact when available. Do not implement code. Return a concise implementation plan, module boundaries, verification strategy, out-of-scope items, and risks."""
    artifact = create_structured(
        client,
        model=model_id,
        system=system,
        messages=[{"role": "user", "content": _base_context(run, "plan")}],
        schema=PlanArtifact,
        max_tokens=1400,
        retries=1,
    )
    artifact.matched_skills = list(run.matched_skills)
    return artifact.model_dump(mode="json")


def _create_submit_artifact(run: WorkflowRun, *, client: LLMClient, model_id: str) -> dict[str, Any]:
    system = """You produce a submit-stage artifact for an explicit delivery workflow.
Prepare delivery material only. Do not claim commits, pushes, or PRs were created."""
    artifact = create_structured(
        client,
        model=model_id,
        system=system,
        messages=[{"role": "user", "content": _base_context(run, "submit")}],
        schema=SubmitArtifact,
        max_tokens=1200,
        retries=1,
    )
    artifact.matched_skills = list(run.matched_skills)
    return artifact.model_dump(mode="json")


def _base_context(run: WorkflowRun, stage: WorkflowStage) -> str:
    lines = [
        f"Goal:\n{run.goal}",
        f"Stage: {stage}",
        f"Matched skills: {', '.join(run.matched_skills) if run.matched_skills else 'none'}",
        "Existing stage artifacts:",
    ]
    for name, state in run.stages.items():
        if state.output:
            lines.append(f"- {name}: {state.output}")
    return "\n\n".join(lines)
