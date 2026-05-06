from pathlib import Path

from mybot.planning.planner import AgentPlan
from mybot.sessions import Session


def test_approved_plan_prompt_is_ready_for_build_execution():
    from mybot.cli.plan_handlers import _PLAN_METADATA_KEY, _PLAN_STATUS_METADATA_KEY, _approved_plan_prompt

    session = Session.empty("chat-1")
    plan = AgentPlan(
        goal="实现任务看板",
        steps=[
            {
                "index": 1,
                "description": "阅读规格",
                "expected_outcome": "明确文件和接口要求",
                "suggested_tools": ["read_file"],
                "target_files": ["SPEC.md", "smoke_test.py"],
                "done_when": "已理解必需文件和接口契约",
                "verification_hint": "能列出 required files / endpoint contract",
            },
            {
                "index": 2,
                "description": "实现并验证",
                "expected_outcome": "smoke test 通过",
                "suggested_tools": ["apply_patch", "bash"],
                "target_files": ["app.py", "routes.py"],
                "done_when": "smoke test 通过",
                "verification_hint": "运行 smoke test",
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
    assert "Target files: SPEC.md, smoke_test.py" in prompt
    assert "Done when: smoke test 通过" in prompt
    assert "Verification hint: 运行 smoke test" in prompt
