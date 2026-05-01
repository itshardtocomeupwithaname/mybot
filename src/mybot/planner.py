from __future__ import annotations

from pydantic import BaseModel, Field

from mybot.intent import IntentPolicy
from mybot.llm.adapter import LLMClient
from mybot.structured import create_structured


class PlanStep(BaseModel):
    index: int
    description: str
    expected_outcome: str
    suggested_tools: list[str] = Field(default_factory=list)


class AgentPlan(BaseModel):
    goal: str
    steps: list[PlanStep]
    risk_notes: list[str] = Field(default_factory=list)


def create_plan(
    client: LLMClient,
    *,
    model_id: str,
    user_goal: str,
    policy: IntentPolicy,
    workspace_hint: str,
) -> AgentPlan:
    system = """You are a planning agent for a local coding assistant.
Break the user's goal into 3-6 concrete, ordered steps. Use natural phases, not tiny file-by-file steps.
Code tasks should include verification. If there are constraints such as not modifying tests, put them in risk_notes.
Return only JSON matching the schema."""
    content = (
        f"Goal:\n{user_goal}\n\n"
        f"Intent: {policy.intent.value}\n"
        f"Reason: {policy.reason}\n"
        f"Workspace hint:\n{workspace_hint}"
    )
    return create_structured(
        client,
        model=model_id,
        system=system,
        messages=[{"role": "user", "content": content}],
        schema=AgentPlan,
        max_tokens=1024,
        retries=1,
    )


def format_plan_for_system(plan: AgentPlan) -> str:
    lines = ["## Current Plan", "", "Goal:", plan.goal.strip(), "", "Steps:"]
    for step in plan.steps:
        tools = f" Suggested tools: {', '.join(step.suggested_tools)}." if step.suggested_tools else ""
        lines.append(f"{step.index}. {step.description} Expected outcome: {step.expected_outcome}.{tools}")
    if plan.risk_notes:
        lines.extend(["", "Risk notes:"])
        for note in plan.risk_notes:
            lines.append(f"- {note}")
    lines.extend([
        "",
        "Use this plan as guidance. You may adapt if tool results reveal new facts.",
        "Do not skip verification when the task has runnable checks or tests.",
    ])
    return "\n".join(lines)


def replan(
    client: LLMClient,
    *,
    model_id: str,
    user_goal: str,
    current_plan: AgentPlan,
    progress_summary: str,
) -> AgentPlan:
    system = """Revise the current plan for a local coding assistant.
Keep the original goal, incorporate new evidence, avoid repeating completed work, and return only JSON matching the schema."""
    content = (
        f"Goal:\n{user_goal}\n\n"
        f"Current plan:\n{current_plan.model_dump_json()}\n\n"
        f"Progress summary / replan reason:\n{progress_summary}"
    )
    return create_structured(
        client,
        model=model_id,
        system=system,
        messages=[{"role": "user", "content": content}],
        schema=AgentPlan,
        max_tokens=1024,
        retries=1,
    )
