"""LLM client factory: selects adapter based on provider setting."""

from __future__ import annotations

from mybot.app.config import Settings
from mybot.llm.adapter import LLMClient
from mybot.llm.anthropic_adapter import AnthropicAdapter
from mybot.llm.openai_adapter import OpenAIAdapter


def create_llm_client(settings: Settings) -> LLMClient:
    if settings.provider == "openai":
        return OpenAIAdapter(api_key=settings.api_key, base_url=settings.base_url)
    return AnthropicAdapter(api_key=settings.api_key, base_url=settings.base_url)
