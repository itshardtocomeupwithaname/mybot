from mybot.planning.intent import IntentType, IntentPolicy
from mybot.planning.planner import AgentPlan, create_plan, create_plan_text, format_plan_for_system, parse_plan_text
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


def test_create_plan_text_streams_human_readable_plan():
    chunks: list[str] = []
    client = FakeLLMClient([
        text_response("目标：修复测试\n\n步骤：\n1. 读规格\n2. 修改代码\n\n风险提示：\n- 不要改测试")
    ])
    text = create_plan_text(
        client,
        model_id="m",
        user_goal="修复测试",
        policy=_policy(),
        workspace_hint=".",
        on_text=chunks.append,
    )
    assert "目标：修复测试" in text
    assert chunks


def test_parse_plan_text_returns_structured_plan():
    client = FakeLLMClient([
        text_response(
            '{"goal":"修复测试","steps":[{"index":1,"description":"读规格","expected_outcome":"明确要求","suggested_tools":[]}],"risk_notes":["不要改测试"]}'
        )
    ])
    plan = parse_plan_text(client, model_id="m", plan_text="目标：修复测试")
    assert plan.goal == "修复测试"
    assert plan.risk_notes == ["不要改测试"]


def test_format_plan_for_system_includes_steps_and_risks():
    plan = AgentPlan.model_validate(
        {
            "goal": "修复测试",
            "steps": [
                {
                    "index": 1,
                    "description": "读规格",
                    "expected_outcome": "明确要求",
                    "suggested_tools": ["read_file"],
                    "target_files": ["SPEC.md", "smoke_test.py"],
                    "done_when": "明确必需文件和验收要求",
                    "verification_hint": "列出 required files 和关键断言",
                }
            ],
            "risk_notes": ["不要改测试"],
        }
    )
    text = format_plan_for_system(plan)
    assert "## Current Plan" in text
    assert "读规格" in text
    assert "不要改测试" in text
    assert "Target files: SPEC.md, smoke_test.py" in text
    assert "Done when: 明确必需文件和验收要求" in text
    assert "Verification hint: 列出 required files 和关键断言" in text
