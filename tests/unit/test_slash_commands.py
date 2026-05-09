from mybot.cli.slash_commands import format_slash_help


def test_remote_help_lists_only_supported_remote_commands():
    text = format_slash_help(mode="remote")

    assert "/help" in text
    assert "/status" in text
    assert "/new" in text
    assert "/init" in text
    assert "/mcp" in text
    assert "/plan" not in text
    assert "/build" not in text
    assert "/clear-plan" not in text
    assert "/session" not in text
    assert "/compact" not in text


def test_cli_help_keeps_cli_only_commands():
    text = format_slash_help(mode="cli")

    assert "/plan" in text
    assert "/build" in text
    assert "/clear-plan" in text
    assert "/session" in text
    assert "/compact" in text
