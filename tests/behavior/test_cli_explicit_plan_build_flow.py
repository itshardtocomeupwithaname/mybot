from mybot.planning.planner import AgentPlan
from mybot.sessions import Session


def test_explicit_plan_then_build_flow(monkeypatch, settings):
    from mybot.cli.plan_handlers import (
        _MODE_METADATA_KEY,
        _PLAN_METADATA_KEY,
        _PLAN_STATUS_METADATA_KEY,
        _approved_plan_prompt,
        _handle_slash_build,
        _handle_slash_plan,
        _maybe_generate_plan_in_plan_mode,
    )

    session = Session.empty("chat-1")

    handled = _handle_slash_plan("/plan", session=session, settings=settings, client=object())
    assert handled is True
    assert session.metadata[_MODE_METADATA_KEY] == "plan"
    assert _PLAN_METADATA_KEY not in session.metadata

    monkeypatch.setattr(
        "mybot.cli.plan_handlers.classify_intent",
        lambda query, client, model_id: None,
    )
    monkeypatch.setattr(
        "mybot.cli.plan_handlers.create_plan_text",
        lambda client, model_id, user_goal, policy, workspace_hint, on_text=None: "目标：帮我修复库存服务\n\n步骤：\n1. 阅读规格\n2. 实现并验证\n\n风险提示：\n- 不要修改 smoke_test.py",
    )
    monkeypatch.setattr(
        "mybot.cli.plan_handlers.parse_plan_text",
        lambda client, model_id, plan_text: AgentPlan(
            goal="帮我修复库存服务",
            steps=[
                {
                    "index": 1,
                    "description": "阅读规格",
                    "expected_outcome": "明确要求",
                    "suggested_tools": ["read_file"],
                    "target_files": ["SPEC.md"],
                    "done_when": "已理解验收要求",
                    "verification_hint": "列出必需文件/接口",
                },
                {
                    "index": 2,
                    "description": "实现并验证",
                    "expected_outcome": "smoke test 通过",
                    "suggested_tools": ["apply_patch", "bash"],
                    "target_files": ["app.py"],
                    "done_when": "smoke test 通过",
                    "verification_hint": "运行 smoke test",
                },
            ],
            risk_notes=["不要修改 smoke_test.py"],
        ),
    )

    planned = _maybe_generate_plan_in_plan_mode(
        query="帮我修复库存服务",
        session=session,
        settings=settings,
        client=object(),
    )
    assert planned is True
    assert session.metadata[_PLAN_STATUS_METADATA_KEY] == "draft"
    assert session.metadata[_PLAN_METADATA_KEY]["goal"] == "帮我修复库存服务"

    switched = _handle_slash_build("/build", session=session)
    assert switched is True
    assert session.metadata[_MODE_METADATA_KEY] == "build"
    assert session.metadata[_PLAN_STATUS_METADATA_KEY] == "approved"

    prompt = _approved_plan_prompt(session)
    assert "## Approved Plan" in prompt
    assert "帮我修复库存服务" in prompt
    assert "smoke test 通过" in prompt
    assert "Done when: smoke test 通过" in prompt
    assert "Verification hint: 运行 smoke test" in prompt
