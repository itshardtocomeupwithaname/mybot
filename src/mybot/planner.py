from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel, Field

from mybot.intent import IntentPolicy
from mybot.llm.adapter import LLMClient
from mybot.structured import create_structured


class PlanStep(BaseModel):
    index: int
    description: str
    expected_outcome: str
    suggested_tools: list[str] = Field(default_factory=list)
    target_files: list[str] = Field(default_factory=list)
    verification_hint: str = ""
    done_when: str = ""


class AgentPlan(BaseModel):
    goal: str
    steps: list[PlanStep]
    risk_notes: list[str] = Field(default_factory=list)


def create_plan_text(
    client: LLMClient,
    *,
    model_id: str,
    user_goal: str,
    policy: IntentPolicy,
    workspace_hint: str,
    on_text: Callable[[str], None] | None = None,
) -> str:
    system = """You are in plan mode for a local coding assistant.
Do not execute or claim code changes. Produce a concise Chinese implementation plan for the user's goal.
Use this format:
目标：...

步骤：
1. ...
2. ...

风险提示：
- ...

If there are no special risks, omit the risk section."""
    content = (
        f"Goal:\n{user_goal}\n\n"
        f"Intent: {policy.intent.value}\n"
        f"Reason: {policy.reason}\n"
        f"Workspace hint:\n{workspace_hint}"
    )
    stream = client.stream_create(
        model=model_id,
        system=system,
        messages=[{"role": "user", "content": content}],
        tools=[],
        max_tokens=1024,
    )
    parts: list[str] = []
    try:
        for chunk in stream.text_stream:
            parts.append(chunk)
            if on_text is not None:
                on_text(chunk)
        response = stream.get_final_response()
        text = "".join(parts).strip()
        return text or _response_text(response)
    finally:
        stream.cleanup()


def parse_plan_text(
    client: LLMClient,
    *,
    model_id: str,
    plan_text: str,
) -> AgentPlan:
    system = """Convert the following Chinese plan text into JSON matching the AgentPlan schema.
Keep the goal, ordered steps, expected outcomes, and risk notes. Return only JSON."""
    return create_structured(
        client,
        model=model_id,
        system=system,
        messages=[{"role": "user", "content": plan_text}],
        schema=AgentPlan,
        max_tokens=1024,
        retries=1,
    )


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
For each step, include likely target_files, a short verification_hint, and a concise done_when condition when possible.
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
        if step.target_files:
            lines.append(f"   Target files: {', '.join(step.target_files)}")
        if step.done_when:
            lines.append(f"   Done when: {step.done_when}")
        if step.verification_hint:
            lines.append(f"   Verification hint: {step.verification_hint}")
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


def _response_text(response) -> str:
    parts: list[str] = []
    for block in response.content:
        if getattr(block, "type", None) == "text":
            parts.append(getattr(block, "text", ""))
    return "".join(parts).strip()
