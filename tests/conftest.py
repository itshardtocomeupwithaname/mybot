from __future__ import annotations

import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


from mybot.app.config import Settings


@pytest.fixture
def tmp_workdir(tmp_path: Path) -> Path:
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    return workdir


@pytest.fixture
def tmp_state_dir(tmp_path: Path) -> Path:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    return state_dir


@pytest.fixture
def settings(tmp_workdir: Path, tmp_state_dir: Path) -> Settings:
    return Settings(
        workdir=tmp_workdir,
        state_dir=tmp_state_dir,
        active_model="default",
        models={"default": {"api_type": "anthropic", "model_id": "fake-model", "api_key": "fake-key", "base_url": None}},
        model_id="fake-model",
        api_key="fake-key",
        base_url=None,
        max_tokens=1024,
        token_threshold=1000,
        keep_recent=1,
        min_replace_len=5,
        summarize_max_chars=5000,
        summarize_tail_messages=2,
        consolidated_prefix_max_chars=8000,
        consolidate_min_tail_messages=1,
        consolidate_max_rounds=4,
        tool_result_max_chars=200,
        log_level="INFO",
        log_file=None,
        stream_output=True,
        web_search_provider="auto",
        tavily_api_key="",
        web_search_timeout=10,
        mcp_servers={},
        api_type="anthropic",
        server={"enabled": False, "transport": "qq", "remote_safe_mode": True, "max_reply_images": 5},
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


def text_response(text: str, *, input_tokens: int = 0, output_tokens: int = 0) -> LLMResponse:
    return LLMResponse(
        content=[TextBlock(text=text)],
        stop_reason="end_turn",
        usage=TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens),
    )


def tool_response(tool_id: str, tool_name: str, tool_input: dict) -> LLMResponse:
    return LLMResponse(
        content=[ToolUseBlock(id=tool_id, name=tool_name, input=tool_input)],
        stop_reason="tool_use",
        usage=TokenUsage(),
    )
