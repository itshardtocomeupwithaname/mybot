from mybot.sessions import Session


def test_current_mode_and_plan_status_helpers():
    from mybot.cli.plan_handlers import _MODE_METADATA_KEY, _PLAN_STATUS_METADATA_KEY, _current_mode, _current_plan_status

    session = Session.empty("chat-1")
    assert _current_mode(session) == "build"
    assert _current_plan_status(session) == "none"

    session.metadata[_MODE_METADATA_KEY] = "plan"
    session.metadata[_PLAN_STATUS_METADATA_KEY] = "draft"
    assert _current_mode(session) == "plan"
    assert _current_plan_status(session) == "draft"


def test_toggle_agent_mode_build_to_plan_and_back():
    from mybot.cli.plan_handlers import _MODE_METADATA_KEY, _PLAN_STATUS_METADATA_KEY, _toggle_agent_mode

    session = Session.empty("chat-1")
    mode, status = _toggle_agent_mode(session)
    assert mode == "plan"
    assert session.metadata[_MODE_METADATA_KEY] == "plan"

    session.metadata[_PLAN_STATUS_METADATA_KEY] = "draft"
    mode, status = _toggle_agent_mode(session)
    assert mode == "build"
    assert session.metadata[_MODE_METADATA_KEY] == "build"
    assert session.metadata[_PLAN_STATUS_METADATA_KEY] == "approved"


def test_prompt_prefix_reflects_mode():
    from mybot.cli.plan_handlers import _MODE_METADATA_KEY, _prompt_prefix

    session = Session.empty("chat-1")
    assert "[BUILD]" in _prompt_prefix(session)
    assert "\x1b[34m" in _prompt_prefix(session)
    session.metadata[_MODE_METADATA_KEY] = "plan"
    assert "[PLAN]" in _prompt_prefix(session)
    assert "\x1b[33m" in _prompt_prefix(session)
