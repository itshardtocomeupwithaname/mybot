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


def test_build_tool_registry_merges_mcp_tools(monkeypatch, settings):
    monkeypatch.setattr(registry, "SubagentManager", DummySubagentManager)

    handlers, tools = definitions.build_tool_registry(
        settings,
        FakeLLMClient(),
        mcp_manager=DummyMCPManager(),
    )

    assert handlers["mcp__demo"](value="x") == "mcp:x"
    assert any(tool["name"] == "mcp__demo" for tool in tools)
