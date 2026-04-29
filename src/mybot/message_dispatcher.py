from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field

from mybot.message_router import MessageRouter, extract_remote_slash_command
from mybot.transports.base import IncomingMessage, ReplyCallback, ReplyPayload, text_reply

log = logging.getLogger(__name__)


@dataclass
class QueuedMessage:
    incoming: IncomingMessage
    reply: ReplyCallback
    received_at: float


@dataclass
class SessionQueue:
    queue: deque[QueuedMessage] = field(default_factory=deque)
    running: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)


class MessageDispatcher:
    THINKING_TEXT = "mybot 正在思考..."

    def __init__(self, router: MessageRouter) -> None:
        self._router = router
        self._states: dict[str, SessionQueue] = {}
        self._states_lock = threading.Lock()

    def submit(self, incoming: IncomingMessage, reply: ReplyCallback) -> None:
        decision = self._router.inspect(incoming)
        if not decision.accepted:
            if decision.reply_text:
                self._safe_reply(reply, text_reply(decision.reply_text))
            return

        session_key = decision.session_key
        if not session_key:
            return

        state = self._get_or_create_state(session_key)
        command = extract_remote_slash_command(incoming.text)
        if command is not None:
            if command == "/new":
                with state.lock:
                    busy = state.running or bool(state.queue)
                if busy:
                    self._safe_reply(
                        reply,
                        text_reply("当前会话仍有任务在处理中，请稍后再发送 /new。"),
                    )
                    return
            try:
                immediate = self._router.handle_immediate_command(
                    incoming,
                    session_key=session_key,
                )
            except Exception as exc:
                log.warning("immediate command failed for %s: %s", session_key, exc, exc_info=True)
                self._safe_reply(reply, text_reply(f"处理失败：{exc}"))
                return
            if immediate is not None:
                self._safe_reply(reply, immediate)
                return

        queued = QueuedMessage(incoming=incoming, reply=reply, received_at=time.time())

        with state.lock:
            ahead = 1 + len(state.queue)
            state.queue.append(queued)
            if state.running:
                self._safe_reply(
                    reply,
                    text_reply(f"已收到，当前会话还有任务在处理中，已加入队列（前面 {ahead} 条）。"),
                )
                return
            state.running = True

        self._safe_reply(reply, text_reply(self.THINKING_TEXT))

        worker = threading.Thread(
            target=self._worker,
            args=(session_key, state),
            name=f"message-dispatcher-{session_key}",
            daemon=True,
        )
        worker.start()

    def _get_or_create_state(self, session_key: str) -> SessionQueue:
        with self._states_lock:
            state = self._states.get(session_key)
            if state is None:
                state = SessionQueue()
                self._states[session_key] = state
            return state

    def _worker(self, session_key: str, state: SessionQueue) -> None:
        while True:
            with state.lock:
                if not state.queue:
                    state.running = False
                    return
                queued = state.queue.popleft()

            try:
                result = self._router.handle_message(
                    queued.incoming,
                    session_key=session_key,
                    progress_reply=queued.reply,
                )
                if result.text or result.image_paths:
                    self._safe_reply(queued.reply, result)
            except Exception as exc:
                log.warning("message dispatch failed for %s: %s", session_key, exc, exc_info=True)
                self._safe_reply(queued.reply, text_reply(f"处理失败：{exc}"))

    @staticmethod
    def _safe_reply(reply: ReplyCallback, payload: ReplyPayload) -> None:
        try:
            reply(payload)
        except Exception as exc:
            log.warning("reply callback failed: %s", exc, exc_info=True)
