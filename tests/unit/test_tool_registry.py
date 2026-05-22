from mybot.tools import registry
from mybot.tools import definitions

from tests.helpers import FakeLLMClient


class DummySubagentManager:
    last_init = None

    def __init__(self, **kwargs):
        DummySubagentManager.last_init = kwargs

    def run(self, task: str) -> str:
        return f"subagent:{task}"


class DummyMCPManager:
    def get_handlers(self):
        return {"mcp__demo": lambda **kwargs: f"mcp:{kwargs['value']}"}

    def get_tools(self):
        return [{"name": "mcp__demo", "input_schema": {"type": "object"}}]


def test_build_tool_registry_includes_subagent_and_compact(monkeypatch, settings):
    monkeypatch.setattr(registry, "SubagentManager", DummySubagentManager)

    handlers, tools = definitions.build_tool_registry(settings, FakeLLMClient())

    assert "compact" in handlers
    assert "apply_patch" in handlers
    assert "list_tools" in handlers
    assert "read_user_profile" in handlers
    assert "update_user_profile" in handlers
    assert "list_skills" in handlers
    assert "read_skill" in handlers
    assert "run_subagent" in handlers
    assert "screenshot" in handlers
    assert "ocr_screenshot" in handlers
    assert "click_text" in handlers
    assert "click" in handlers
    assert "press_keys" in handlers
    assert "scroll" in handlers
    assert "open_url" in handlers
    assert handlers["run_subagent"](task="scan") == "subagent:scan"
    assert any(tool["name"] == "run_subagent" for tool in tools)
    assert any(tool["name"] == "apply_patch" for tool in tools)
    assert any(tool["name"] == "list_tools" for tool in tools)
    assert any(tool["name"] == "read_user_profile" for tool in tools)
    assert any(tool["name"] == "update_user_profile" for tool in tools)
    assert any(tool["name"] == "list_skills" for tool in tools)
    assert any(tool["name"] == "read_skill" for tool in tools)
    read_skill_tool = next(tool for tool in tools if tool["name"] == "read_skill")
    assert "additional resources" in read_skill_tool["description"]
    assert "final output/report format" in read_skill_tool["description"]
    assert any(tool["name"] == "screenshot" for tool in tools)
    assert any(tool["name"] == "ocr_screenshot" for tool in tools)
    assert any(tool["name"] == "click_text" for tool in tools)
    assert any(tool["name"] == "click" for tool in tools)
    assert any(tool["name"] == "press_keys" for tool in tools)
    assert any(tool["name"] == "scroll" for tool in tools)
    assert any(tool["name"] == "focus_window" for tool in tools)
    child_tool_names = [tool["name"] for tool in DummySubagentManager.last_init["child_tools"]]
    assert "compact" not in child_tool_names
    assert "run_subagent" not in child_tool_names
    assert "read_user_profile" not in child_tool_names
    assert "update_user_profile" not in child_tool_names
    assert "list_skills" in child_tool_names
    assert "read_skill" in child_tool_names
    result = handlers["bash"](command='python -c "print(1)"')
    assert "1" in result
    listed = handlers["list_tools"]()
    assert "Available tools in this session:" in listed
    assert "- list_tools:" in listed
    assert "- bash:" in listed


def test_build_tool_registry_merges_mcp_tools(monkeypatch, settings):
    monkeypatch.setattr(registry, "SubagentManager", DummySubagentManager)

    handlers, tools = definitions.build_tool_registry(
        settings,
        FakeLLMClient(),
        mcp_manager=DummyMCPManager(),
    )

    assert handlers["mcp__demo"](value="x") == "mcp:x"
    assert any(tool["name"] == "mcp__demo" for tool in tools)
    listed = handlers["list_tools"]()
    assert "[mcp]" in listed
    assert "- mcp__demo" in listed


def test_bash_handler_passes_state_dir_for_background(monkeypatch, settings):
    captured = {}

    def fake_run_bash(command, workdir, background=False, name=None, state_dir=None):
        captured.update(
            {
                "command": command,
                "workdir": workdir,
                "background": background,
                "name": name,
                "state_dir": state_dir,
            }
        )
        return "ok"

    monkeypatch.setattr(registry, "run_bash", fake_run_bash)

    handlers, _tools = registry._standard_tool_handlers(settings), None
    result = handlers["bash"](command="npm run dev", background=True, name="web")

    assert result == "ok"
    assert captured["workdir"] == settings.workdir
    assert captured["state_dir"] == settings.state_dir
    assert captured["background"] is True
