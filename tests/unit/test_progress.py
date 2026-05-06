from mybot.planning.progress import (
    looks_like_verification_command,
    looks_like_verification_failure,
    should_trigger_max_tool_rounds,
    should_trigger_repeated_tool_failure,
)


def test_detects_verification_command_and_failure():
    assert looks_like_verification_command("python smoke_test.py") is True
    assert looks_like_verification_failure("python smoke_test.py", "Traceback: boom") is True
    assert looks_like_verification_failure("python app.py", "Traceback: boom") is False


def test_repeated_tool_failure_trigger():
    streaks = {}
    assert should_trigger_repeated_tool_failure("read_file", "error", streaks) is False
    assert should_trigger_repeated_tool_failure("read_file", "error", streaks) is True
    assert should_trigger_repeated_tool_failure("read_file", "success", streaks) is False


def test_max_tool_rounds_trigger():
    assert should_trigger_max_tool_rounds(19, 20) is False
    assert should_trigger_max_tool_rounds(20, 20) is True
