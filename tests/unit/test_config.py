import json
from pathlib import Path

import pytest

from mybot.app import config
from mybot.app import prompt


def test_ensure_config_file_creates_defaults(tmp_path: Path):
    path = tmp_path / "config.json"

    config.ensure_config_file(path)

    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["active_model"] == ""
    assert data["models"] == {}
    assert data["max_tokens"] == 32768
    assert data["stream_output"] is True
    assert data["web_search_provider"] == "auto"
    assert data["server"]["transport"] == "qq"
    assert data["server"]["max_reply_images"] == 5
    assert data["transports"]["qq"]["sandbox"] is True


def test_load_and_sync_config_keys_backfills_missing_values(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "active_model": "default",
                "models": {
                    "default": {
                        "api_type": "anthropic",
                        "model_id": "m",
                        "api_key": "k",
                        "base_url": None,
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    data = config.load_and_sync_config_keys(path)

    assert data["models"]["default"]["model_id"] == "m"
    assert data["models"]["default"]["api_type"] == "anthropic"
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert "stream_output" in persisted
    assert persisted["server"]["remote_safe_mode"] is True


def test_load_and_sync_config_keys_recursively_backfills_nested_transport_fields(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "active_model": "default",
                "models": {
                    "default": {
                        "api_type": "anthropic",
                        "model_id": "m",
                        "api_key": "k",
                        "base_url": None,
                    }
                },
                "server": {"enabled": True},
                "transports": {"qq": {"enabled": True, "allowed_users": ["u1"]}},
            }
        ),
        encoding="utf-8",
    )

    data = config.load_and_sync_config_keys(path)

    assert data["server"]["transport"] == "qq"
    assert data["server"]["max_reply_images"] == 5
    assert data["transports"]["qq"]["sandbox"] is True
    assert data["transports"]["qq"]["allowed_users"] == ["u1"]


def test_load_settings_parses_custom_values(tmp_path: Path, monkeypatch):
    workdir = tmp_path / "wd"
    state_dir = tmp_path / "state"
    log_path = tmp_path / "custom.log"
    cfg = tmp_path / "config.json"
    cfg.write_text(
        json.dumps(
            {
                **config.default_config_data(),
                "active_model": "gpt",
                "models": {
                    "gpt": {
                        "api_type": "openai",
                        "model_id": "gpt-4o-mini",
                        "api_key": "secret",
                        "base_url": "https://example.test/v1",
                    }
                },
                "workdir": str(workdir),
                "state_dir": str(state_dir),
                "log_file": str(log_path),
                "stream_output": "off",
                "web_search_provider": "tavily",
                "tavily_api_key": "tvly-test",
                "web_search_timeout": 7,
            }
        ),
        encoding="utf-8",
    )

    settings = config.load_settings(cfg)

    assert settings.api_type == "openai"
    assert settings.active_model == "gpt"
    assert settings.model_id == "gpt-4o-mini"
    assert settings.api_key == "secret"
    assert settings.base_url == "https://example.test/v1"
    assert settings.workdir == workdir.resolve()
    assert settings.state_dir == state_dir.resolve()
    assert settings.log_file == log_path.resolve()
    assert settings.stream_output is False
    assert settings.max_tokens == 32768
    assert settings.web_search_provider == "tavily"
    assert settings.tavily_api_key == "tvly-test"
    assert settings.web_search_timeout == 7


def test_system_prompt_mentions_desktop_vs_playwright_screenshots(tmp_path: Path):
    workdir = tmp_path / "wd"
    state_dir = tmp_path / "state"
    cfg = tmp_path / "config.json"
    workdir.mkdir()
    state_dir.mkdir()
    cfg.write_text(
        json.dumps(
            {
                **config.default_config_data(),
                "active_model": "gpt",
                "models": {
                    "gpt": {
                        "api_type": "openai",
                        "model_id": "gpt-4o-mini",
                        "api_key": "secret",
                        "base_url": None,
                    }
                },
                "workdir": str(workdir),
                "state_dir": str(state_dir),
                "log_file": None,
            }
        ),
        encoding="utf-8",
    )

    settings = config.load_settings(cfg)
    text = prompt.system_prompt(settings, mcp_tools=[{"name": "mcp__playwright__browser_take_screenshot", "description": "Take page screenshot"}])

    assert "desktop, native apps, or the whole screen" in text
    assert "prefer the Playwright screenshot tool" in text
    assert "**Current model profile:** `gpt`" in text
    assert "**Current API type:** `openai`" in text
    assert "**Current model ID:** `gpt-4o-mini`" in text
    assert settings.server["transport"] == "qq"
    assert settings.transports["qq"]["sandbox"] is True


def test_load_settings_uses_default_workdir_and_default_log_file(tmp_path: Path, monkeypatch):
    cfg = tmp_path / "config.json"
    cfg.write_text(
        json.dumps(
            {
                **config.default_config_data(),
                "active_model": "default",
                "models": {
                    "default": {
                        "api_type": "anthropic",
                        "model_id": "m",
                        "api_key": "k",
                        "base_url": None,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    default_wd = tmp_path / "default-workdir"
    default_state = tmp_path / "default-state"
    monkeypatch.setattr(config, "default_workdir", lambda: default_wd)
    monkeypatch.setattr(config, "default_project_state_dir", lambda workdir: default_state)

    settings = config.load_settings(cfg)

    assert settings.workdir == default_wd
    assert settings.state_dir == default_state
    assert settings.log_file == (default_state / config.LOG_DIRNAME / f"{config.date.today().isoformat()}.log").resolve()


def test_load_settings_rejects_invalid_api_type(tmp_path: Path):
    cfg = tmp_path / "config.json"
    cfg.write_text(
        json.dumps(
            {
                **config.default_config_data(),
                "active_model": "default",
                "models": {
                    "default": {
                        "api_type": "bad",
                        "model_id": "m",
                        "api_key": "k",
                        "base_url": None,
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="不支持的 api_type"):
        config.load_settings(cfg)


def test_load_settings_rejects_invalid_web_search_provider(tmp_path: Path):
    cfg = tmp_path / "config.json"
    cfg.write_text(
        json.dumps(
            {
                **config.default_config_data(),
                "active_model": "default",
                "models": {
                    "default": {
                        "api_type": "anthropic",
                        "model_id": "m",
                        "api_key": "k",
                        "base_url": None,
                    }
                },
                "web_search_provider": "bad",
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="不支持的 web_search_provider"):
        config.load_settings(cfg)


def test_load_settings_rejects_missing_active_model(tmp_path: Path):
    cfg = tmp_path / "config.json"
    cfg.write_text(
        json.dumps(
            {
                **config.default_config_data(),
                "active_model": "missing",
                "models": {
                    "default": {
                        "api_type": "anthropic",
                        "model_id": "m",
                        "api_key": "k",
                        "base_url": None,
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="active_model 不存在"):
        config.load_settings(cfg)


def test_load_settings_rejects_empty_models(tmp_path: Path):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps(config.default_config_data()), encoding="utf-8")

    with pytest.raises(RuntimeError, match="models 必须是非空对象"):
        config.load_settings(cfg)


def test_credentials_configured_uses_active_profile(tmp_path: Path):
    cfg = tmp_path / "config.json"
    cfg.write_text(
        json.dumps(
            {
                **config.default_config_data(),
                "active_model": "gpt",
                "models": {
                    "claude": {
                        "api_type": "anthropic",
                        "model_id": "claude",
                        "api_key": "",
                        "base_url": None,
                    },
                    "gpt": {
                        "api_type": "openai",
                        "model_id": "gpt-4o-mini",
                        "api_key": "secret",
                        "base_url": None,
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    assert config.credentials_configured(cfg) is True


def test_system_prompt_mentions_agent_md_on_demand_and_includes_user_profile_and_mcp(monkeypatch, tmp_path: Path):
    state_dir = tmp_path / "state"
    global_root = tmp_path / ".mybot"
    settings = config.Settings(
        workdir=tmp_path,
        state_dir=state_dir,
        active_model="default",
        models={"default": {"api_type": "anthropic", "model_id": "m", "api_key": "k", "base_url": None}},
        model_id="m",
        api_key="k",
        base_url=None,
        token_threshold=1,
        max_tokens=32768,
        keep_recent=1,
        min_replace_len=1,
        summarize_max_chars=1,
        summarize_tail_messages=1,
        consolidated_prefix_max_chars=4096,
        consolidate_min_tail_messages=1,
        consolidate_max_rounds=1,
        tool_result_max_chars=1024,
        log_level="INFO",
        log_file=None,
        stream_output=True,
        web_search_provider="auto",
        tavily_api_key="",
        web_search_timeout=10,
        mcp_servers={},
        api_type="anthropic",
        server={"enabled": False, "transport": "qq", "remote_safe_mode": True},
        transports={
            "qq": {
                "enabled": False,
                "allowed_users": [],
                "app_id": "",
                "secret": "",
                "sandbox": True,
            }
        },
    )

    def fake_read(root: Path, name: str) -> str:
        return {
            "USER.md": "user prefers concise answers",
        }[name]

    monkeypatch.setattr(config, "state_dir", lambda: global_root)
    monkeypatch.setattr(prompt, "read_steering_file", fake_read)

    system_prompt_text = config.system_prompt(settings, mcp_tools=[{"name": "mcp__demo", "description": "demo tool"}])

    assert str((tmp_path / "AGENTS.md").resolve()) in system_prompt_text
    assert "read `AGENTS.md` first if it exists" in system_prompt_text
    assert "For casual chat or general questions, do not read it unless needed" in system_prompt_text
    assert "# Steering" not in system_prompt_text
    assert "agents text" not in system_prompt_text
    assert "# User profile" in system_prompt_text
    assert "user prefers concise answers" in system_prompt_text
    assert str((global_root / "USER.md").resolve()) in system_prompt_text
    assert str(state_dir.resolve() / "history") in system_prompt_text
    assert "tools prefixed with `mcp__` are provided by external MCP servers" in system_prompt_text
    assert str(tmp_path.resolve()) in system_prompt_text
    assert "Do not use POSIX heredocs" in system_prompt_text
    assert "python - <<PY" in system_prompt_text
    assert "call `list_tools` instead of answering from memory" in system_prompt_text
    assert "Answer from the `list_tools` result" in system_prompt_text
    assert "call `list_tools` first" in system_prompt_text
    assert "Do not claim tools from other environments or generic assistant capabilities" in system_prompt_text
    assert "Coding skill trigger" in system_prompt_text
    assert "If `coding-flow` is available" in system_prompt_text
    assert "Coding-flow precedence" in system_prompt_text
    assert "Coding-flow completion gate" in system_prompt_text
    assert "final assistant response must follow the skill's required final report template" in system_prompt_text
    assert "missing any required section from the selected skill template" in system_prompt_text
    assert "missing required sections such as Triage / Clarify" not in system_prompt_text
    assert "Ambiguity handling" in system_prompt_text
    assert "obey its Clarify gate" in system_prompt_text
    assert "| Tool | Role |" not in system_prompt_text
    assert "read_user_profile" in system_prompt_text
    assert "update_user_profile" in system_prompt_text
    assert "list_tools" in system_prompt_text
    assert "list_skills" in system_prompt_text
    assert "read_skill" in system_prompt_text
    assert "When a task may benefit from a skill" in system_prompt_text
    assert "call `list_skills` before proceeding" in system_prompt_text
    assert "call `read_skill` with the skill name" in system_prompt_text
    assert "repository-aware coding tasks" in system_prompt_text
    assert "if `coding-flow` is available" in system_prompt_text
    assert "workflow and Clarify gate override generic coding guidance" in system_prompt_text
    assert "template is mandatory for the final assistant response" in system_prompt_text
    assert "requires reading additional resources" in system_prompt_text
    assert "project skills first, then user skills" in system_prompt_text
    assert "install a skill without specifying scope" in system_prompt_text
    assert "`~/.mybot/skills`" in system_prompt_text
    assert "`<workspace>/skills`" in system_prompt_text
    assert "<skills>" not in system_prompt_text
    assert "<skill source=" not in system_prompt_text
    assert "read its SKILL.md file using the read_file tool" not in system_prompt_text
    assert "`USER.md`** with `read_user_profile` then `update_user_profile`" in system_prompt_text
    assert "update `USER.md` with `read_file` then `replace_in_file`" not in system_prompt_text
    assert "local personal automation and coding assistant" in system_prompt_text
    assert "everyday questions, computer control, web lookup, and software engineering tasks" in system_prompt_text
    assert "without forcing a code/project workflow" in system_prompt_text
    assert "edit_file" not in system_prompt_text
