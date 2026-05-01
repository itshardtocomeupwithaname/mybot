from __future__ import annotations

from pydantic import BaseModel

from mybot.llm.adapter import LLMClient
from mybot.planner import AgentPlan
from mybot.structured import create_structured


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
