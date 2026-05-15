"""Provider-specific request view preparation for same-model metadata replay."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from mybot.llm.model_ref import ModelRef, same_model


def normalize_common_content(content: Any):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return deepcopy(content)

    normalized = []
    for part in content:
        if isinstance(part, str):
            normalized.append(part)
            continue
        if not isinstance(part, dict):
            normalized.append(str(part))
            continue

        part_type = part.get("type")
        if part_type == "text":
            normalized.append({"type": "text", "text": str(part.get("text") or "")})
        elif part_type == "tool_use":
            normalized.append(
                {
                    "type": "tool_use",
                    "id": str(part.get("id") or ""),
                    "name": str(part.get("name") or ""),
                    "input": deepcopy(part.get("input") if isinstance(part.get("input"), dict) else {}),
                }
            )
        elif part_type == "tool_result":
            normalized.append(
                {
                    "type": "tool_result",
                    "tool_use_id": str(part.get("tool_use_id") or ""),
                    "content": deepcopy(part.get("content") if "content" in part else ""),
                }
            )
    return normalized


class BaseProviderPolicy:
    def _downgrade_foreign_message(self, msg: dict[str, Any]) -> dict[str, Any]:
        role = msg.get("role")
        content = normalize_common_content(msg.get("content"))
        model = msg.get("model") if isinstance(msg.get("model"), dict) else {}
        profile = str(model.get("profile") or "unknown-provider")
        model_id = str(model.get("model_id") or "unknown-model")

        if isinstance(content, str):
            text = content
        elif isinstance(content, list):
            lines: list[str] = []
            for part in content:
                if not isinstance(part, dict):
                    lines.append(str(part))
                    continue
                part_type = part.get("type")
                if part_type == "text":
                    value = str(part.get("text") or "").strip()
                    if value:
                        lines.append(value)
                elif part_type == "tool_use":
                    lines.append(
                        f"Previous model {profile}/{model_id} used tool `{part.get('name', '')}` with input {part.get('input', {})}."
                    )
                elif part_type == "tool_result":
                    result = str(part.get("content") or "")
                    if len(result) > 400:
                        result = result[:400] + "..."
                    lines.append(f"Previous tool result from {profile}/{model_id}: {result}")
            text = "\n".join(line for line in lines if line).strip()
        else:
            text = str(content)

        if not text:
            text = f"Previous conversation note from {profile}/{model_id}."

        return {"role": "user", "content": text}

    def _common_message(self, msg: dict[str, Any]) -> dict[str, Any]:
        return {
            "role": msg.get("role"),
            "content": normalize_common_content(msg.get("content")),
        }

    def _profile_metadata(self, msg: dict[str, Any], target: ModelRef) -> dict[str, Any]:
        provider_metadata = msg.get("provider_metadata")
        if not isinstance(provider_metadata, dict):
            return {}
        profile_metadata = provider_metadata.get(target.profile)
        return profile_metadata if isinstance(profile_metadata, dict) else {}

    def prepare_message(self, *, msg: dict[str, Any], target: ModelRef) -> dict[str, Any]:
        if not isinstance(msg.get("model"), dict):
            return self._common_message(msg)
        if not same_model(msg, target):
            return self._downgrade_foreign_message(msg)
        out = self._common_message(msg)
        return self.restore_same_model_fields(base=out, msg=msg, target=target)

    def restore_same_model_fields(self, *, base: dict[str, Any], msg: dict[str, Any], target: ModelRef) -> dict[str, Any]:
        del msg, target
        return base


class OpenAIProviderPolicy(BaseProviderPolicy):
    def restore_same_model_fields(self, *, base: dict[str, Any], msg: dict[str, Any], target: ModelRef) -> dict[str, Any]:
        metadata = self._profile_metadata(msg, target)
        if "reasoning_content" in metadata:
            base["reasoning_content"] = str(metadata.get("reasoning_content") or "")
        return base


class AnthropicProviderPolicy(BaseProviderPolicy):
    def restore_same_model_fields(self, *, base: dict[str, Any], msg: dict[str, Any], target: ModelRef) -> dict[str, Any]:
        metadata = self._profile_metadata(msg, target)
        thinking = metadata.get("thinking")
        signature = metadata.get("signature")
        if thinking is not None:
            content = base["content"]
            if not isinstance(content, list):
                content = [{"type": "text", "text": str(content)}]
            content = [
                {"type": "thinking", "thinking": str(thinking), "signature": str(signature or "")},
                *content,
            ]
            base["content"] = content
        return base


def get_provider_policy(*, profile: str, api_type: str) -> BaseProviderPolicy:
    del profile
    if api_type == "openai":
        return OpenAIProviderPolicy()
    if api_type == "anthropic":
        return AnthropicProviderPolicy()
    return BaseProviderPolicy()
