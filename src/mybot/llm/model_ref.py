"""Model source references used to isolate provider-specific message fields."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ModelRef:
    profile: str
    api_type: str
    model_id: str

    def to_dict(self) -> dict[str, str]:
        return {
            "profile": self.profile,
            "api_type": self.api_type,
            "model_id": self.model_id,
        }


def model_ref_from_settings(settings: Any) -> ModelRef:
    return ModelRef(
        profile=str(settings.active_model),
        api_type=str(settings.api_type),
        model_id=str(settings.model_id),
    )


def model_ref_from_message(msg: dict[str, Any]) -> ModelRef | None:
    raw = msg.get("model")
    if not isinstance(raw, dict):
        return None
    profile = raw.get("profile")
    api_type = raw.get("api_type")
    model_id = raw.get("model_id")
    if not profile or not api_type or not model_id:
        return None
    return ModelRef(
        profile=str(profile),
        api_type=str(api_type),
        model_id=str(model_id),
    )


def same_model(msg: dict[str, Any], target: ModelRef) -> bool:
    source = model_ref_from_message(msg)
    return source == target
