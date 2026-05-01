from mybot.intent import IntentType, IntentPolicy
from mybot.planner import AgentPlan, create_plan, format_plan_for_system
from tests.helpers import FakeLLMClient, text_response


def _policy() -> IntentPolicy:
    return IntentPolicy(
        intent=IntentType.DEBUG_FIX,
        needs_tools=True,
        needs_plan=True,
        allow_edits=True,
        should_run_verification=True,
        confidence=0.9,
        reason="debug task",
    )


def test_create_plan_returns_structured_plan():
    client = FakeLLMClient([
        text_response(
            '{"goal":"修复测试","steps":[{"index":1,"description":"读规格","expected_outcome":"明确要求","suggested_tools":["read_file"]}],"risk_notes":["不要改测试"]}'
        )
    ])
    plan = create_plan(client, model_id="m", user_goal="修复测试", policy=_policy(), workspace_hint=".")
    assert plan.goal == "修复测试"
    assert plan.steps[0].description == "读规格"


def test_format_plan_for_system_includes_steps_and_risks():
    plan = AgentPlan.model_validate(
        {
            "goal": "修复测试",
            "steps": [{"index": 1, "description": "读规格", "expected_outcome": "明确要求", "suggested_tools": ["read_file"]}],
            "risk_notes": ["不要改测试"],
        }
    )
    text = format_plan_for_system(plan)
    assert "## Current Plan" in text
    assert "读规格" in text
    assert "不要改测试" in text
