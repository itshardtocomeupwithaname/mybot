import json
from pathlib import Path

from mybot.app import config
from mybot.cli import commands


class FakeClient:
    def __init__(self, *, profile=None):
        self.profile = profile


def _write_config(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                **config.default_config_data(),
                "active_model": "claude",
                "models": {
                    "claude": {
                        "api_type": "anthropic",
                        "model_id": "claude",
                        "api_key": "secret-a",
                        "base_url": None,
                    },
                    "gpt": {
                        "api_type": "openai",
                        "model_id": "gpt-4o-mini",
                        "api_key": "secret-b",
                        "base_url": "https://example.test/v1",
                    },
                },
            }
        ),
        encoding="utf-8",
    )


def test_handle_slash_model_number_switches_and_reloads_runtime(tmp_path: Path, monkeypatch):
    cfg = tmp_path / "config.json"
    _write_config(cfg)
    monkeypatch.setattr(commands, "create_llm_client", lambda settings: FakeClient(profile=settings.active_model))
    monkeypatch.setattr(commands, "build_tool_registry", lambda settings, client, mcp_manager=None: ({"x": object()}, [{"name": "x"}]))
    monkeypatch.setattr(commands.Prompt, "ask", lambda *args, **kwargs: "2")

    result = commands._handle_slash_model("/model", cfg_path=cfg, mcp_manager=None)

    assert result is not False
    assert result is not None
    settings, client, handlers, tools, tracker = result
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data["active_model"] == "gpt"
    assert settings.active_model == "gpt"
    assert settings.api_type == "openai"
    assert settings.model_id == "gpt-4o-mini"
    assert isinstance(client, FakeClient)
    assert client.profile == "gpt"
    assert handlers
    assert tools == [{"name": "x"}]
    assert tracker.model_id == "gpt-4o-mini"


def test_handle_slash_model_rejects_out_of_range_number(tmp_path: Path, monkeypatch):
    cfg = tmp_path / "config.json"
    _write_config(cfg)
    called = False

    def fake_create_llm_client(settings):
        nonlocal called
        called = True
        return FakeClient()

    monkeypatch.setattr(commands, "create_llm_client", fake_create_llm_client)
    monkeypatch.setattr(commands.Prompt, "ask", lambda *args, **kwargs: "9")

    result = commands._handle_slash_model("/model", cfg_path=cfg, mcp_manager=None)

    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert result is None
    assert data["active_model"] == "claude"
    assert called is False


def test_handle_slash_model_add_reloads_runtime(tmp_path: Path, monkeypatch):
    cfg = tmp_path / "config.json"
    _write_config(cfg)
    monkeypatch.setattr(commands, "create_llm_client", lambda settings: FakeClient(profile=settings.active_model))
    monkeypatch.setattr(commands, "build_tool_registry", lambda settings, client, mcp_manager=None: ({"x": object()}, [{"name": "x"}]))
    monkeypatch.setattr(commands.Prompt, "ask", lambda *args, **kwargs: "add")

    def fake_interactive_config(path: Path, *, reconfigure: bool) -> None:
        data = json.loads(path.read_text(encoding="utf-8"))
        data["models"]["new"] = {
            "api_type": "openai",
            "model_id": "new-model",
            "api_key": "secret-c",
            "base_url": None,
        }
        data["active_model"] = "new"
        path.write_text(json.dumps(data), encoding="utf-8")

    monkeypatch.setattr(commands, "run_interactive_config", fake_interactive_config)

    result = commands._handle_slash_model("/model", cfg_path=cfg, mcp_manager=None)

    assert result is not False
    assert result is not None
    settings, _, _, _, tracker = result
    assert settings.active_model == "new"
    assert settings.model_id == "new-model"
    assert tracker.model_id == "new-model"


def test_handle_slash_model_ignores_other_commands(tmp_path: Path):
    assert commands._handle_slash_model("/status", cfg_path=tmp_path / "config.json", mcp_manager=None) is False
