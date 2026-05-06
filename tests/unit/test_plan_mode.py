from mybot.planning.planner import AgentPlan


def test_render_approved_plan_prompt(settings):
    from mybot.cli.plan_handlers import _PLAN_METADATA_KEY, _PLAN_STATUS_METADATA_KEY, _approved_plan_prompt
    from mybot.sessions import Session

    plan = AgentPlan(
        goal="修复问题",
        steps=[
            {
                "index": 1,
                "description": "读规格",
                "expected_outcome": "明确要求",
                "suggested_tools": [],
                "target_files": ["SPEC.md"],
                "done_when": "已明确验收要求",
                "verification_hint": "能说明关键约束",
            }
        ],
        risk_notes=["不要改测试"],
    )
    session = Session.empty("chat-1")
    session.metadata[_PLAN_METADATA_KEY] = plan.model_dump(mode="json")
    session.metadata[_PLAN_STATUS_METADATA_KEY] = "approved"
    prompt = _approved_plan_prompt(session)
    assert "## Approved Plan" in prompt
    assert "修复问题" in prompt
    assert "不要改测试" in prompt


def test_consume_plan_approval_transitions_status():
    from mybot.cli.plan_handlers import _PLAN_METADATA_KEY, _PLAN_STATUS_METADATA_KEY, _MODE_METADATA_KEY, _handle_slash_build
    from mybot.sessions import Session

    plan = AgentPlan(
        goal="修复问题",
        steps=[
            {
                "index": 1,
                "description": "读规格",
                "expected_outcome": "明确要求",
                "suggested_tools": [],
                "target_files": ["SPEC.md"],
                "done_when": "已明确验收要求",
                "verification_hint": "能说明关键约束",
            }
        ],
        risk_notes=[],
    )
    session = Session.empty("chat-1")
    session.metadata[_PLAN_METADATA_KEY] = plan.model_dump(mode="json")
    session.metadata[_PLAN_STATUS_METADATA_KEY] = "draft"
    session.metadata[_MODE_METADATA_KEY] = "plan"
    handled = _handle_slash_build("/build", session=session)
    assert handled is True
    assert session.metadata[_PLAN_STATUS_METADATA_KEY] == "approved"
    assert session.metadata[_MODE_METADATA_KEY] == "build"


def test_handle_slash_plan_only_switches_mode(monkeypatch):
    from mybot.cli.plan_handlers import _MODE_METADATA_KEY, _handle_slash_plan
    from mybot.sessions import Session

    session = Session.empty("chat-1")
    handled = _handle_slash_plan("/plan", session=session, settings=object(), client=object())
    assert handled is True
    assert session.metadata[_MODE_METADATA_KEY] == "plan"


def test_plan_mode_input_generates_draft_plan(monkeypatch, settings):
    from mybot.cli.plan_handlers import _MODE_METADATA_KEY, _PLAN_METADATA_KEY, _PLAN_STATUS_METADATA_KEY, _maybe_generate_plan_in_plan_mode
    from mybot.sessions import Session

    session = Session.empty("chat-1")
    session.metadata[_MODE_METADATA_KEY] = "plan"

    class FakeClient:
        pass

    monkeypatch.setattr(
        "mybot.cli.plan_handlers.classify_intent",
        lambda query, client, model_id: None,
    )
    monkeypatch.setattr(
        "mybot.cli.plan_handlers.create_plan_text",
        lambda client, model_id, user_goal, policy, workspace_hint, on_text=None: "目标：帮我修复库存服务\n\n步骤：\n1. 读规格",
    )
    monkeypatch.setattr(
        "mybot.cli.plan_handlers.parse_plan_text",
        lambda client, model_id, plan_text: AgentPlan(
            goal="帮我修复库存服务",
            steps=[{
                "index": 1,
                "description": "读规格",
                "expected_outcome": "明确要求",
                "suggested_tools": [],
                "target_files": ["SPEC.md"],
                "done_when": "已明确验收要求",
                "verification_hint": "能说明关键约束",
            }],
            risk_notes=[],
        ),
    )

    handled = _maybe_generate_plan_in_plan_mode(
        query="帮我修复库存服务",
        session=session,
        settings=settings,
        client=FakeClient(),
    )
    assert handled is True
    assert session.metadata[_PLAN_STATUS_METADATA_KEY] == "draft"
    assert session.metadata[_PLAN_METADATA_KEY]["goal"] == "帮我修复库存服务"


def test_format_status_shows_mode_and_plan_status(settings):
    from mybot.sessions import Session
    from mybot.cli.slash_commands import format_status

    session = Session.empty("chat-1")
    session.metadata["mode"] = "plan"
    session.metadata["plan_status"] = "draft"
    text = format_status(mode="cli", settings=settings, session=session)
    assert "agent_mode: plan" in text
    assert "plan_status: draft" in text
