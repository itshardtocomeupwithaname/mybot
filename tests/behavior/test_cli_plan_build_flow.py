from pathlib import Path

from mybot.planner import AgentPlan
from mybot.session import Session


def test_approved_plan_prompt_is_ready_for_build_execution():
    from mybot.cli import _PLAN_METADATA_KEY, _PLAN_STATUS_METADATA_KEY, _approved_plan_prompt

    session = Session.empty("chat-1")
    plan = AgentPlan(
        goal="实现任务看板",
        steps=[
            {
                "index": 1,
                "description": "阅读规格",
                "expected_outcome": "明确文件和接口要求",
                "suggested_tools": ["read_file"],
            },
            {
                "index": 2,
                "description": "实现并验证",
                "expected_outcome": "smoke test 通过",
                "suggested_tools": ["apply_patch", "bash"],
            },
        ],
        risk_notes=["不要修改 smoke_test.py"],
    )
    session.metadata[_PLAN_METADATA_KEY] = plan.model_dump(mode="json")
    session.metadata[_PLAN_STATUS_METADATA_KEY] = "approved"

    prompt = _approved_plan_prompt(session)

    assert "## Approved Plan" in prompt
    assert "实现任务看板" in prompt
    assert "阅读规格" in prompt
    assert "smoke test 通过" in prompt
    assert "不要修改 smoke_test.py" in prompt
    assert "execution guide" in prompt
