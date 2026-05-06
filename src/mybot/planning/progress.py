from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from mybot.llm.adapter import LLMClient
from mybot.planning.planner import AgentPlan, PlanStep
from mybot.planning.structured import create_structured


class ProgressJudgment(BaseModel):
    progress_summary: str
    blocker: str | None = None
    should_continue: bool
    should_replan: bool
    replan_reason: str | None = None
    next_action: str | None = None


def looks_like_verification_command(command: str) -> bool:
    lowered = command.lower()
    return any(token in lowered for token in ["pytest", "smoke_test", "test", "build", "py_compile"])


def looks_like_verification_failure(command: str, output: str) -> bool:
    if not looks_like_verification_command(command):
        return False
    lowered = output.lower()
    return any(token in output for token in ["Traceback", "AssertionError", "FAILED", "Error:"]) or "failed" in lowered


def should_trigger_repeated_tool_failure(tool_name: str, status: str, streaks: dict[str, int], *, threshold: int = 2) -> bool:
    if status == "error":
        streaks[tool_name] = streaks.get(tool_name, 0) + 1
    else:
        streaks[tool_name] = 0
    return streaks.get(tool_name, 0) >= threshold


def should_trigger_max_tool_rounds(tool_round_count: int, max_tool_rounds: int) -> bool:
    return tool_round_count >= max_tool_rounds


def classify_step_type(step: PlanStep) -> str:
    lower_description = (step.description or "").lower()
    lower_hint = (step.verification_hint or "").lower()
    lower_done = (step.done_when or "").lower()
    joined = f"{lower_description} {lower_hint} {lower_done}"
    if any(token in joined for token in ["verify", "smoke", "pytest", "run", "validate", "测试"]):
        return "verify"
    if any(token in joined for token in ["implement", "业务", "behavior", "logic", "route", "服务", "接口"]):
        return "implement"
    if any(token in joined for token in ["read", "inspect", "understand", "spec", "search", "阅读"]):
        return "read"
    if any(token in joined for token in ["scaffold", "create", "setup", "directory", "structure", "文件"]):
        return "scaffold"
    if step.target_files:
        return "scaffold"
    return "read"


def judge_step_completion(
    *,
    step: PlanStep,
    workspace: Path | None,
    recent_tool_names: list[str],
    recent_touched_files: set[str],
) -> str:
    step_type = classify_step_type(step)
    target_files = {str(path) for path in step.target_files} if step.target_files else set()
    verification_hint = (step.verification_hint or "").lower()
    if workspace is not None and target_files:
        try:
            files_exist = all((workspace / path).exists() for path in step.target_files)
        except Exception:
            files_exist = False
    else:
        files_exist = False
    touched_targets = bool(target_files & recent_touched_files)
    used_mutation = any(name in {"write_file", "replace_in_file", "apply_patch"} for name in recent_tool_names)
    used_verification = any(
        name in {"bash"}
        and any(token in verification_hint for token in ["smoke", "pytest", "test", "run", "validate", "测试"])
        for name in recent_tool_names
    ) or any("verification" in name for name in recent_tool_names)
    if step_type == "verify":
        if used_verification or touched_targets or used_mutation:
            return "completed"
        return "pending"
    if step_type == "implement":
        if touched_targets or used_mutation:
            return "completed"
        return "pending"
    if step_type == "scaffold":
        if files_exist or touched_targets:
            return "completed"
        return "pending"
    if step_type == "read":
        if any(name in {"read_file", "glob", "grep"} for name in recent_tool_names):
            return "completed"
        return "pending"
    return "pending"


def should_replan_for_step(
    *,
    step: PlanStep,
    workspace: Path | None,
    recent_tool_names: list[str],
    recent_touched_files: set[str],
    consecutive_same_step: int,
) -> bool:
    step_completion = judge_step_completion(
        step=step,
        workspace=workspace,
        recent_tool_names=recent_tool_names,
        recent_touched_files=recent_touched_files,
    )
    if step_completion == "completed":
        return False
    if consecutive_same_step >= 3:
        return True
    return False


def judge_progress(
    client: LLMClient,
    *,
    model_id: str,
    user_goal: str,
    plan: AgentPlan,
    event: str,
    recent_context: str,
) -> ProgressJudgment:
    system = """You judge progress for a planned local coding task.
Return only JSON matching the schema. Decide whether execution should continue, replan, or stop with a blocker."""
    content = (
        f"Goal:\n{user_goal}\n\n"
        f"Plan:\n{plan.model_dump_json()}\n\n"
        f"Trigger event:\n{event}\n\n"
        f"Recent context:\n{recent_context}"
    )
    return create_structured(
        client,
        model=model_id,
        system=system,
        messages=[{"role": "user", "content": content}],
        schema=ProgressJudgment,
        max_tokens=768,
        retries=1,
    )
