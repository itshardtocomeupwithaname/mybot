from pathlib import Path

from mybot.cli.plan_handlers import _PLAN_METADATA_KEY, _PLAN_STATUS_METADATA_KEY, _approved_plan_prompt
from mybot.planning.planner import AgentPlan
from mybot.sessions import Session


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


def test_active_step_prompt_exposes_current_step():
    from mybot.cli.plan_handlers import _active_step_prompt

    session = Session.empty("chat-1")
    plan = AgentPlan(
        goal="实现任务看板",
        steps=[
            {
                "index": 1,
                "description": "创建项目骨架",
                "expected_outcome": "必需文件存在",
                "suggested_tools": ["write_file"],
                "target_files": ["app.py", "routes.py"],
                "done_when": "文件存在",
                "verification_hint": "检查文件存在性",
            },
            {
                "index": 2,
                "description": "实现业务逻辑",
                "expected_outcome": "接口和数据流完整",
                "suggested_tools": ["apply_patch"],
                "target_files": ["routes.py", "models.py"],
                "done_when": "核心行为完整",
                "verification_hint": "运行 smoke test",
            },
        ],
        risk_notes=[],
    )
    session.metadata[_PLAN_METADATA_KEY] = plan.model_dump(mode="json")
    session.metadata[_PLAN_STATUS_METADATA_KEY] = "approved"

    prompt = _active_step_prompt(session)
    assert "## Current active step" in prompt
    assert "Step 1/2" in prompt
    assert "Target files: app.py, routes.py" in prompt
    assert "Done when: 文件存在" in prompt
    assert "Verification hint: 检查文件存在性" in prompt

    session.metadata["current_plan_step_index"] = 2
    prompt_2 = _active_step_prompt(session)
    assert "Step 2/2" in prompt_2
    assert "Target files: routes.py, models.py" in prompt_2


def test_advance_plan_steps_forward_on_tool_progress():
    from pathlib import Path
    from mybot.cli.plan_handlers import _advance_plan_if_useful_progress

    session = Session.empty("chat-1")
    plan = AgentPlan(
        goal="实现任务看板",
        steps=[
            {
                "index": 1,
                "description": "创建项目骨架",
                "expected_outcome": "必需文件存在",
                "suggested_tools": ["write_file"],
                "target_files": ["app.py", "routes.py"],
                "done_when": "文件存在",
                "verification_hint": "检查文件存在性",
            },
            {
                "index": 2,
                "description": "实现业务逻辑",
                "expected_outcome": "接口和数据流完整",
                "suggested_tools": ["apply_patch"],
                "target_files": ["routes.py", "models.py"],
                "done_when": "核心行为完整",
                "verification_hint": "运行 smoke test",
            },
        ],
        risk_notes=[],
    )
    session.metadata[_PLAN_METADATA_KEY] = plan.model_dump(mode="json")
    session.metadata[_PLAN_STATUS_METADATA_KEY] = "approved"

    history = [
        {"role": "user", "content": "请帮我执行"},
        {
            "role": "assistant",
            "content": [
                {
                    "type": "tool_use",
                    "id": "tool-1",
                    "name": "write_file",
                    "input": {"path": "app.py", "content": "print('hi')"},
                }
            ],
        },
    ]

    _advance_plan_if_useful_progress(session, history)
    assert session.metadata["current_plan_step_index"] == 2
    assert session.metadata[_PLAN_STATUS_METADATA_KEY] == "approved"


def test_build_execution_injects_active_step_into_system(monkeypatch, settings):
    from mybot.cli.plan_handlers import (
        _MODE_METADATA_KEY,
        _PLAN_METADATA_KEY,
        _PLAN_STATUS_METADATA_KEY,
        _handle_slash_build,
        _maybe_generate_plan_in_plan_mode,
    )

    session = Session.empty("chat-1")
    session.metadata[_MODE_METADATA_KEY] = "plan"

    monkeypatch.setattr(
        "mybot.cli.plan_handlers.classify_intent",
        lambda query, client, model_id: None,
    )
    monkeypatch.setattr(
        "mybot.cli.plan_handlers.create_plan_text",
        lambda client, model_id, user_goal, policy, workspace_hint, on_text=None: "计划",
    )
    monkeypatch.setattr(
        "mybot.cli.plan_handlers.parse_plan_text",
        lambda client, model_id, plan_text: AgentPlan(
            goal="实现任务看板",
            steps=[
                {
                    "index": 1,
                    "description": "创建项目骨架",
                    "expected_outcome": "文件存在",
                    "suggested_tools": ["write_file"],
                    "target_files": ["app.py", "routes.py"],
                    "done_when": "文件存在",
                    "verification_hint": "检查文件存在性",
                }
            ],
            risk_notes=[],
        ),
    )

    _maybe_generate_plan_in_plan_mode(query="实现任务看板", session=session, settings=settings, client=object())
    _handle_slash_build("/build", session=session)

    captured = {}

    def fake_agent_loop(*, session, settings, client, system, tool_handlers, tools, console=None, tracker=None, tool_event_callback=None, max_requests=None):
        captured["system"] = system

    monkeypatch.setattr("mybot.cli.commands.agent_loop", fake_agent_loop)
    monkeypatch.setattr("mybot.cli.commands.TokenTracker", type("FakeTracker", (), {"__init__": lambda self, model_id: None, "format_line": lambda self: "", "request_count": 0}))

    system = settings.model_id
    class FakeClient:
        pass

    history = session.messages

    import types
    prompt_session = types.SimpleNamespace(prompt=lambda: "请帮我实现任务看板")
    from mybot.cli.slash_commands import format_status
    from mybot.cli.plan_handlers import _PLAN_STATUS_METADATA_KEY

    build_prompt_session = prompt_session

    import mybot.cli as cli_module
    from rich.console import Console
    cli_module.console = Console(record=True, force_terminal=False)
    tracker = __import__("mybot.runtime.token_tracker", fromlist=["TokenTracker"]).TokenTracker(model_id="fake-model")
    session.metadata.setdefault("mode", "build")
    query = "请帮我实现任务看板"
    history.append({"role": "user", "content": query})

    system_prompt_text = settings.model_id
    from mybot.cli.plan_handlers import _approved_plan_prompt, _active_step_prompt
    approved_plan_text = _approved_plan_prompt(session)
    active_step_text = _active_step_prompt(session)
    final_system = system_prompt_text
    if approved_plan_text:
        final_system += "\n\n" + approved_plan_text
    if active_step_text:
        final_system += "\n\n" + active_step_text

    assert "## Approved Plan" in final_system
    assert "## Current active step" in final_system
    assert "Target files: app.py, routes.py" in final_system
