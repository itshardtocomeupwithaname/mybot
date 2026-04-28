from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Protocol


@dataclass(frozen=True)
class IncomingMessage:
    transport: str
    conversation_id: str
    sender_id: str
    text: str
    is_group: bool = False
    mentioned: bool = False
    raw: dict[str, Any] | None = None


@dataclass(frozen=True)
class ReplyPayload:
    text: str | None = None
    image_paths: tuple[str, ...] = ()


def text_reply(text: str) -> ReplyPayload:
    return ReplyPayload(text=text)


ReplyCallback = Callable[[ReplyPayload], None]
SubmitHandler = Callable[[IncomingMessage, ReplyCallback], None]


class Transport(Protocol):
    name: str

    def run(self, handler: SubmitHandler) -> None:
        ...
