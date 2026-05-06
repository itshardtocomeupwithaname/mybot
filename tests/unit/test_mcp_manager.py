from mybot.remote.mcp_manager import MCPManager, _parse_mcp_servers


def test_parse_mcp_servers_normalizes_values():
    parsed = _parse_mcp_servers(
        {
            "demo": {
                "command": "python",
                "args": ["-m", "demo"],
                "env": {"A": 1},
                "transport": "HTTP",
                "url": " https://example.com ",
            }
        }
    )

    cfg = parsed["demo"]
    assert cfg.command == "python"
    assert cfg.args == ["-m", "demo"]
    assert cfg.env == {"A": "1"}
    assert cfg.transport == "http"
    assert cfg.url == "https://example.com"


def test_mcp_manager_handlers_and_error_paths(tmp_path):
    manager = MCPManager({}, tmp_path)
    manager._tools = [{"name": "mcp__demo"}]
    manager._tool_to_server = {"mcp__demo": "server1"}
    manager._server_status = {"server1": "failed"}

    handlers = manager.get_handlers()

    assert handlers["mcp__demo"]() == "Error: MCP server 'server1' is not connected"
    assert manager.call_tool("mcp__missing", {}) == "Error: unknown MCP tool 'mcp__missing'"
