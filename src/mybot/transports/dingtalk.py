from __future__ import annotations

from pathlib import Path
import logging
from typing import Any, Callable

from mybot.transports.base import IncomingMessage, ReplyCallback, ReplyPayload, SubmitHandler

log = logging.getLogger(__name__)


def _field(source: Any, *names: str) -> Any:
    if isinstance(source, dict):
        for name in names:
            if name in source:
                return source[name]
        return None
    for name in names:
        if hasattr(source, name):
            return getattr(source, name)
    return None


def _event_payload(raw: Any) -> Any:
    if isinstance(raw, dict):
        return raw
    data = getattr(raw, "data", None)
    if isinstance(data, dict):
        return data
    to_dict = getattr(raw, "to_dict", None)
    if callable(to_dict):
        try:
            return to_dict()
        except Exception:
            return raw
    return raw


def _is_mentioned(event: Any, robot_code: str) -> bool:
    direct = _field(event, "mentioned", "is_at", "isAt", "isInAtList", "is_in_at_list")
    if isinstance(direct, str):
        return direct.strip().lower() in {"1", "true", "yes", "on"}
    if direct:
        return True

    at_users = _field(event, "at_users", "atUsers", "at_user_ids", "atUserIds")
    if not isinstance(at_users, list):
        return False
    robot = robot_code.strip()
    return any(str(item).strip() == robot for item in at_users)


def parse_dingtalk_event(raw: Any, *, robot_code: str) -> IncomingMessage | None:
    event = _event_payload(raw)
    msg_type = str(_field(event, "msgtype", "msgType", "message_type", "messageType") or "").strip().lower()
    if msg_type and msg_type != "text":
        return None

    text_obj = _field(event, "text")
    if isinstance(text_obj, dict):
        text = str(text_obj.get("content") or text_obj.get("text") or "").strip()
    else:
        text = str(_field(event, "content", "text_content", "textContent") or "").strip()
    if not text:
        return None

    sender_id = str(
        _field(event, "sender_staff_id", "senderStaffId", "staffId", "sender_id", "senderId") or ""
    ).strip()
    conversation_id = str(_field(event, "conversation_id", "conversationId", "cid", "chatId") or "").strip()
    conversation_type = str(_field(event, "conversation_type", "conversationType") or "").strip().lower()
    if not sender_id or not conversation_id:
        return None

    return IncomingMessage(
        transport="dingtalk",
        conversation_id=conversation_id,
        sender_id=sender_id,
        text=text,
        is_group=conversation_type not in {"", "1", "single", "private"},
        mentioned=_is_mentioned(event, robot_code),
        raw=event if isinstance(event, dict) else None,
    )


class _SdkDingtalkRuntime:
    def __init__(self, config: dict) -> None:
        self._config = config

    def run(self, on_message: Callable[[Any, ReplyCallback], None]) -> None:
        try:
            import dingtalk_stream
            from dingtalk_stream.chatbot import ChatbotMessage
        except ImportError as exc:
            raise RuntimeError("缺少 dingtalk-stream 依赖，请先安装后再运行 mybot serve") from exc

        credential = dingtalk_stream.Credential(
            self._config["client_id"],
            self._config["client_secret"],
        )
        outer = self
        handler_base = getattr(
            dingtalk_stream,
            "AsyncChatbotHandler",
            getattr(dingtalk_stream, "ChatbotHandler", object),
        )
        topics = [ChatbotMessage.TOPIC]
        if getattr(ChatbotMessage, "DELEGATE_TOPIC", None):
            topics.append(ChatbotMessage.DELEGATE_TOPIC)

        class _CallbackHandler(handler_base):
            def process(self, callback: Any):
                outer._process_callback(self, callback, on_message)
                return None

        client = dingtalk_stream.DingTalkStreamClient(credential)
        for topic in topics:
            client.register_callback_handler(topic, _CallbackHandler())
        log.info("dingtalk registered callback topics: %s", ", ".join(topics))

        if hasattr(client, "start_forever"):
            client.start_forever()
            return
        if hasattr(client, "start"):
            client.start()
            return
        raise RuntimeError("当前 dingtalk-stream SDK client 缺少 start/start_forever 方法")

    def _process_callback(
        self,
        handler: Any,
        callback: Any,
        on_message: Callable[[Any, ReplyCallback], None],
    ) -> None:
        message = self._chatbot_message(callback)

        def reply(payload: ReplyPayload) -> None:
            self._reply_payload(handler, message, callback, payload)

        log.info("dingtalk callback received: %s", _truncate(str(callback)))
        on_message(callback, reply)

    @staticmethod
    def _chatbot_message(callback: Any) -> Any:
        if not hasattr(callback, "data"):
            return callback
        try:
            from dingtalk_stream.chatbot import ChatbotMessage

            return ChatbotMessage.from_dict(callback.data)
        except Exception:
            return callback

    @staticmethod
    def _reply_text(handler: Any, message: Any, callback: Any, text: str) -> None:
        method = getattr(handler, "reply_text", None) or getattr(handler, "replyText", None)
        if callable(method):
            method(text, message)
            return

        fallback = getattr(callback, "reply", None)
        if callable(fallback):
            fallback({"msgtype": "text", "text": {"content": text}})
            return

        raise RuntimeError("当前 dingtalk callback 对象不支持文本回复")

    @classmethod
    def _reply_payload(cls, handler: Any, message: Any, callback: Any, payload: ReplyPayload) -> None:
        if payload.text:
            cls._reply_text(handler, message, callback, payload.text)
        if payload.image_paths:
            cls._reply_images_card(handler, message, payload.image_paths)

    @staticmethod
    def _reply_images_card(handler: Any, message: Any, image_paths: tuple[str, ...]) -> None:
        client = getattr(handler, "dingtalk_client", None)
        upload = getattr(client, "upload_to_dingtalk", None) if client is not None else None
        if not callable(upload):
            raise RuntimeError("当前 dingtalk handler 不支持图片上传")
        reply_card = getattr(handler, "reply_card", None)
        if not callable(reply_card):
            raise RuntimeError("当前 dingtalk handler 不支持图片卡片回复")

        media_ids: list[str] = []
        for image_path in image_paths:
            path = Path(image_path)
            if not path.is_file():
                raise RuntimeError(f"截图文件不存在: {image_path}")
            media_id = upload(
                path.read_bytes(),
                filetype="image",
                filename=path.name,
                mimetype=_image_mimetype(path),
            )
            if not media_id:
                raise RuntimeError(f"截图上传失败: {image_path}")
            media_ids.append(media_id)

        try:
            from dingtalk_stream.interactive_card import generate_multi_text_image_card_data
        except ImportError as exc:
            raise RuntimeError("当前 dingtalk-stream 缺少 interactive_card 模块") from exc

        card_data = generate_multi_text_image_card_data(
            title="截图结果",
            logo="",
            texts=[],
            images=media_ids,
        )
        card_id = reply_card(card_data, message)
        if not card_id:
            raise RuntimeError("钉钉图片卡片发送失败")
        log.info("dingtalk image card sent: images=%s card_id=%s", len(media_ids), card_id)


class DingtalkTransport:
    name = "dingtalk"

    def __init__(
        self,
        config: dict,
        *,
        runtime_factory: Callable[[dict], Any] | None = None,
    ) -> None:
        self._config = config
        self._runtime_factory = runtime_factory or _SdkDingtalkRuntime

    def run(self, handler: SubmitHandler) -> None:
        runtime = self._runtime_factory(self._config)

        def _on_message(raw: Any, reply: ReplyCallback) -> None:
            incoming = parse_dingtalk_event(
                raw,
                robot_code=str(self._config.get("robot_code") or ""),
            )
            if incoming is not None:
                handler(incoming, reply)

        runtime.run(_on_message)


def _truncate(text: str, limit: int = 1000) -> str:
    return text if len(text) <= limit else text[:limit] + "..."


def _image_mimetype(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".jpg" or suffix == ".jpeg":
        return "image/jpeg"
    return "image/png"
