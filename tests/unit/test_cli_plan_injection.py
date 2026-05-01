from pathlib import Path

from mybot.cli import _PLAN_METADATA_KEY, _PLAN_STATUS_METADATA_KEY, _approved_plan_prompt
from mybot.planner import AgentPlan
from mybot.session import Session


def test_approved_plan_prompt_contains_execution_guide():
    session = Session.empty("chat-1")
    plan = AgentPlan(
        goal="修复库存服务",
        steps=[
            {
                "index": 1,
                "description": "阅读规格",
                "expected_outcome": "明确验收要求",
                "suggested_tools": [],
            }
        ],
        risk_notes=["不要修改 smoke_test.py"],
    )
    session.metadata[_PLAN_METADATA_KEY] = plan.model_dump(mode="json")
    session.metadata[_PLAN_STATUS_METADATA_KEY] = "approved"
    prompt = _approved_plan_prompt(session)
    assert "## Approved Plan" in prompt
    assert "修复库存服务" in prompt
    assert "不要修改 smoke_test.py" in prompt
    assert "execution guide" in prompt
