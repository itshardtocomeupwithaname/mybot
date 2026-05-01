from __future__ import annotations

import json
import re
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from mybot.llm.adapter import LLMClient


T = TypeVar("T", bound=BaseModel)


class StructuredOutputError(RuntimeError):
    pass


def create_structured(
    client: LLMClient,
    *,
    model: str,
    system: str,
    messages: list,
    schema: type[T],
    max_tokens: int = 1024,
    retries: int = 1,
) -> T:
    schema_text = json.dumps(schema.model_json_schema(), ensure_ascii=False, indent=2)
    structured_system = (
        system.rstrip()
        + "\n\nReturn only valid JSON matching this JSON Schema. Do not wrap it in markdown.\n"
        + schema_text
    )
    last_error: Exception | None = None
    attempt_messages = list(messages)
    for _ in range(max(0, retries) + 1):
        response = client.create(
            model=model,
            system=structured_system,
            messages=attempt_messages,
            tools=[],
            max_tokens=max_tokens,
        )
        text = _response_text(response)
        try:
            payload = extract_json_object(text)
            return schema.model_validate(payload)
        except (json.JSONDecodeError, ValidationError, StructuredOutputError) as exc:
            last_error = exc
            attempt_messages = [
                *messages,
                {
                    "role": "user",
                    "content": (
                        "Your previous response did not match the required JSON schema. "
                        f"Error: {exc}. Return only corrected JSON."
                    ),
                },
            ]
    raise StructuredOutputError(f"structured output failed: {last_error}")


def extract_json_object(text: str) -> dict:
    stripped = text.strip()
    if not stripped:
        raise StructuredOutputError("empty structured response")
    try:
        value = json.loads(stripped)
        if not isinstance(value, dict):
            raise StructuredOutputError("structured response is not a JSON object")
        return value
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{.*\}", stripped, re.DOTALL)
    if not match:
        raise StructuredOutputError("no JSON object found")
    value = json.loads(match.group(0))
    if not isinstance(value, dict):
        raise StructuredOutputError("extracted JSON is not an object")
    return value


def _response_text(response) -> str:
    parts: list[str] = []
    for block in response.content:
        if getattr(block, "type", None) == "text":
            parts.append(getattr(block, "text", ""))
    return "".join(parts)
