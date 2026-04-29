from __future__ import annotations

import threading
import time

from mybot.message_dispatcher import MessageDispatcher
from mybot.message_router import MessageRouteDecision
from mybot.transports.base import IncomingMessage, ReplyPayload


def _wait_until(predicate, timeout: float = 2.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("timed out waiting for condition")


class _FakeRouter:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self._gate = threading.Event()
        self._gate.set()

    def inspect(self, incoming: IncomingMessage) -> MessageRouteDecision:
        return MessageRouteDecision(accepted=True, session_key=f"key:{incoming.conversation_id}")

    def handle_immediate_command(
        self,
        incoming: IncomingMessage,
        *,
        session_key: str | None = None,
    ) -> ReplyPayload | None:
        return None

    def handle_message(
        self,
        incoming: IncomingMessage,
        *,
        session_key: str | None = None,
        progress_reply=None,
    ) -> ReplyPayload:
        self._gate.wait(timeout=2)
        self.calls.append((session_key or "", incoming.text))
        return ReplyPayload(text=f"done:{incoming.text}")


def _reply_texts(replies: list[ReplyPayload]) -> list[str | None]:
    return [payload.text for payload in replies]


def test_dispatcher_processes_same_session_in_fifo_order():
    router = _FakeRouter()
    router._gate.clear()
    dispatcher = MessageDispatcher(router)
    replies: list[ReplyPayload] = []

    for text in ("one", "two", "three"):
        dispatcher.submit(
            IncomingMessage("dingtalk", "conv-1", "user-1", text),
            replies.append,
        )

    _wait_until(lambda: len(replies) == 3)
    assert replies[0].text == MessageDispatcher.THINKING_TEXT
    router._gate.set()
    _wait_until(lambda: len(router.calls) == 3)
    _wait_until(lambda: len(replies) == 6)

    assert router.calls == [
        ("key:conv-1", "one"),
        ("key:conv-1", "two"),
        ("key:conv-1", "three"),
    ]
    assert replies[1].text == "已收到，当前会话还有任务在处理中，已加入队列（前面 1 条）。"
    assert replies[2].text == "已收到，当前会话还有任务在处理中，已加入队列（前面 2 条）。"
    assert _reply_texts(replies[-3:]) == ["done:one", "done:two", "done:three"]


def test_dispatcher_sends_queue_ack_and_final_reply_for_busy_session():
    router = _FakeRouter()
    router._gate.clear()
    dispatcher = MessageDispatcher(router)
    first_replies: list[ReplyPayload] = []
    second_replies: list[ReplyPayload] = []

    dispatcher.submit(
        IncomingMessage("dingtalk", "conv-1", "user-1", "first"),
        first_replies.append,
    )
    dispatcher.submit(
        IncomingMessage("dingtalk", "conv-1", "user-1", "second"),
        second_replies.append,
    )

    _wait_until(lambda: _reply_texts(first_replies) == [MessageDispatcher.THINKING_TEXT])
    _wait_until(lambda: bool(second_replies))
    assert second_replies[0].text == "已收到，当前会话还有任务在处理中，已加入队列（前面 1 条）。"

    router._gate.set()
    _wait_until(lambda: first_replies[-1].text == "done:first")
    _wait_until(lambda: second_replies[-1].text == "done:second")


def test_dispatcher_allows_parallel_sessions():
    router = _FakeRouter()
    router._gate.clear()
    dispatcher = MessageDispatcher(router)
    first_replies: list[ReplyPayload] = []
    second_replies: list[ReplyPayload] = []

    dispatcher.submit(
        IncomingMessage("dingtalk", "conv-1", "user-1", "first"),
        first_replies.append,
    )

    _wait_until(lambda: _reply_texts(first_replies) == [MessageDispatcher.THINKING_TEXT])

    router._gate.set()
    dispatcher.submit(
        IncomingMessage("dingtalk", "conv-2", "user-2", "second"),
        second_replies.append,
    )

    _wait_until(lambda: second_replies and second_replies[0].text == MessageDispatcher.THINKING_TEXT)
    _wait_until(lambda: any(payload.text == "done:second" for payload in second_replies))


def test_dispatcher_continues_after_handler_failure():
    class _FlakyRouter(_FakeRouter):
        def __init__(self) -> None:
            super().__init__()
            self._failed = False

        def handle_message(
            self,
            incoming: IncomingMessage,
            *,
            session_key: str | None = None,
            progress_reply=None,
        ) -> str:
            if not self._failed:
                self._failed = True
                raise RuntimeError("boom")
            return super().handle_message(
                incoming,
                session_key=session_key,
                progress_reply=progress_reply,
            )

    router = _FlakyRouter()
    dispatcher = MessageDispatcher(router)
    first_replies: list[ReplyPayload] = []
    second_replies: list[ReplyPayload] = []

    dispatcher.submit(
        IncomingMessage("dingtalk", "conv-1", "user-1", "first"),
        first_replies.append,
    )
    dispatcher.submit(
        IncomingMessage("dingtalk", "conv-1", "user-1", "second"),
        second_replies.append,
    )

    _wait_until(lambda: first_replies[-1].text == "处理失败：boom")
    _wait_until(lambda: second_replies[-1].text == "done:second")


def test_dispatcher_sends_thinking_ack_before_first_result():
    router = _FakeRouter()
    router._gate.clear()
    dispatcher = MessageDispatcher(router)
    replies: list[ReplyPayload] = []

    dispatcher.submit(
        IncomingMessage("dingtalk", "conv-1", "user-1", "first"),
        replies.append,
    )

    _wait_until(lambda: _reply_texts(replies) == [MessageDispatcher.THINKING_TEXT])

    router._gate.set()
    _wait_until(lambda: replies[-1].text == "done:first")


def test_dispatcher_forwards_progress_reply_callback():
    class _ProgressRouter(_FakeRouter):
        def handle_message(
            self,
            incoming: IncomingMessage,
            *,
            session_key: str | None = None,
            progress_reply=None,
        ) -> ReplyPayload:
            if progress_reply is not None:
                progress_reply(ReplyPayload(text=f"progress:{incoming.text}"))
            return super().handle_message(incoming, session_key=session_key)

    router = _ProgressRouter()
    dispatcher = MessageDispatcher(router)
    replies: list[ReplyPayload] = []

    dispatcher.submit(
        IncomingMessage("dingtalk", "conv-1", "user-1", "first"),
        replies.append,
    )

    _wait_until(lambda: [payload.text for payload in replies] == [
        MessageDispatcher.THINKING_TEXT,
        "progress:first",
        "done:first",
    ])


def test_dispatcher_replies_to_immediate_command_without_thinking():
    class _CommandRouter(_FakeRouter):
        def handle_immediate_command(
            self,
            incoming: IncomingMessage,
            *,
            session_key: str | None = None,
        ) -> ReplyPayload | None:
            if incoming.text.startswith("/"):
                return ReplyPayload(text=f"status:{session_key}")
            return None

    router = _CommandRouter()
    dispatcher = MessageDispatcher(router)
    replies: list[ReplyPayload] = []

    dispatcher.submit(IncomingMessage("dingtalk", "conv-1", "user-1", "/status"), replies.append)

    assert _reply_texts(replies) == ["status:key:conv-1"]
    assert router.calls == []


def test_dispatcher_replies_to_normalized_immediate_command_without_thinking():
    class _CommandRouter(_FakeRouter):
        def handle_immediate_command(
            self,
            incoming: IncomingMessage,
            *,
            session_key: str | None = None,
        ) -> ReplyPayload | None:
            return ReplyPayload(text="normalized")

    router = _CommandRouter()
    dispatcher = MessageDispatcher(router)
    replies: list[ReplyPayload] = []

    dispatcher.submit(IncomingMessage("dingtalk", "conv-1", "user-1", "／status\u200b"), replies.append)

    assert _reply_texts(replies) == ["normalized"]
    assert router.calls == []


def test_dispatcher_allows_status_while_session_is_busy():
    class _CommandRouter(_FakeRouter):
        def handle_immediate_command(
            self,
            incoming: IncomingMessage,
            *,
            session_key: str | None = None,
        ) -> ReplyPayload | None:
            if incoming.text.startswith("/status"):
                return ReplyPayload(text="status-now")
            return None

    router = _CommandRouter()
    router._gate.clear()
    dispatcher = MessageDispatcher(router)
    first_replies: list[ReplyPayload] = []
    status_replies: list[ReplyPayload] = []

    dispatcher.submit(IncomingMessage("dingtalk", "conv-1", "user-1", "long task"), first_replies.append)
    _wait_until(lambda: _reply_texts(first_replies) == [MessageDispatcher.THINKING_TEXT])

    dispatcher.submit(IncomingMessage("dingtalk", "conv-1", "user-1", "/status"), status_replies.append)

    assert _reply_texts(status_replies) == ["status-now"]
    router._gate.set()
    _wait_until(lambda: first_replies[-1].text == "done:long task")


def test_dispatcher_rejects_new_while_session_is_busy():
    router = _FakeRouter()
    router._gate.clear()
    dispatcher = MessageDispatcher(router)
    first_replies: list[ReplyPayload] = []
    new_replies: list[ReplyPayload] = []

    dispatcher.submit(IncomingMessage("dingtalk", "conv-1", "user-1", "long task"), first_replies.append)
    _wait_until(lambda: _reply_texts(first_replies) == [MessageDispatcher.THINKING_TEXT])

    dispatcher.submit(IncomingMessage("dingtalk", "conv-1", "user-1", "/new"), new_replies.append)

    assert _reply_texts(new_replies) == ["当前会话仍有任务在处理中，请稍后再发送 /new。"]
    router._gate.set()
    _wait_until(lambda: first_replies[-1].text == "done:long task")
