from __future__ import annotations

from pathlib import Path
import pytest

from mybot.service import _normalized_dingtalk_config
from mybot.transports.base import ReplyPayload, text_reply
from mybot.transports.dingtalk import DingtalkTransport, _SdkDingtalkRuntime, parse_dingtalk_event


def test_normalized_dingtalk_config_rejects_empty_allowed_users(settings):
    settings = settings.__class__(
        **{
            **settings.__dict__,
            "server": {
                "enabled": True,
                "transport": "dingtalk",
                "remote_safe_mode": True,
            },
            "transports": {
                "dingtalk": {
                    "enabled": True,
                    "mode": "stream",
                    "client_id": "cid",
                    "client_secret": "secret",
                    "robot_code": "robot",
                    "allowed_users": [],
                    "require_at": True,
                }
            },
        }
    )

    with pytest.raises(RuntimeError, match="allowed user"):
        _normalized_dingtalk_config(settings)


def test_normalized_dingtalk_config_uses_default_max_reply_images(settings):
    settings = settings.__class__(
        **{
            **settings.__dict__,
            "server": {
                "enabled": True,
                "transport": "dingtalk",
                "remote_safe_mode": True,
            },
            "transports": {
                "dingtalk": {
                    "enabled": True,
                    "mode": "stream",
                    "client_id": "cid",
                    "client_secret": "secret",
                    "robot_code": "robot",
                    "allowed_users": ["user-1"],
                    "require_at": True,
                }
            },
        }
    )

    cfg = _normalized_dingtalk_config(settings)

    assert cfg["max_reply_images"] == 5
    assert cfg["tool_event_mode"] == "start_and_finish"


def test_parse_dingtalk_event_extracts_text_fields():
    incoming = parse_dingtalk_event(
        {
            "msgtype": "text",
            "text": {"content": "hello"},
            "senderStaffId": "user-1",
            "conversationType": "2",
            "conversationId": "group-1",
            "mentioned": True,
        },
        robot_code="robot-1",
    )

    assert incoming is not None
    assert incoming.text == "hello"
    assert incoming.sender_id == "user-1"
    assert incoming.conversation_id == "group-1"
    assert incoming.is_group is True
    assert incoming.mentioned is True


def test_parse_dingtalk_event_extracts_callback_message_data():
    class _Headers:
        topic = "/v1.0/im/bot/messages/get"

    class _Callback:
        headers = _Headers()
        data = {
            "msgtype": "text",
            "text": {"content": "from callback"},
            "senderStaffId": "staff-1",
            "conversationType": "1",
            "conversationId": "single-1",
        }

    incoming = parse_dingtalk_event(_Callback(), robot_code="robot-1")

    assert incoming is not None
    assert incoming.text == "from callback"
    assert incoming.sender_id == "staff-1"
    assert incoming.conversation_id == "single-1"
    assert incoming.is_group is False


def test_parse_dingtalk_event_ignores_non_text_message():
    incoming = parse_dingtalk_event(
        {
            "msgtype": "image",
            "senderStaffId": "user-1",
            "conversationId": "conv-1",
        },
        robot_code="robot-1",
    )

    assert incoming is None


def test_dingtalk_transport_uses_runtime_and_reply_callback():
    replies: list[ReplyPayload] = []

    class _FakeRuntime:
        def __init__(self, _config):
            pass

        def run(self, on_message):
            on_message(
                {
                    "msgtype": "text",
                    "text": {"content": "ping"},
                    "senderStaffId": "user-1",
                    "conversationId": "conv-1",
                    "conversationType": "1",
                },
                replies.append,
            )

    seen: list[str] = []
    transport = DingtalkTransport(
        {"robot_code": "robot-1"},
        runtime_factory=_FakeRuntime,
    )

    def handler(incoming, reply):
        seen.append(incoming.text)
        reply(text_reply("pong"))

    transport.run(handler)

    assert seen == ["ping"]
    assert replies == [ReplyPayload(text="pong", image_paths=())]


def test_reply_payload_sends_text_and_image(monkeypatch, tmp_path: Path):
    image_path = tmp_path / "screen.png"
    image_path.write_bytes(b"image-bytes")
    uploads: list[tuple[bytes, str, str, str]] = []
    cards: list[tuple[dict, object]] = []

    class _Client:
        def upload_to_dingtalk(self, image_content, filetype="image", filename="image.png", mimetype="image/png"):
            uploads.append((image_content, filetype, filename, mimetype))
            return "media-1"

    class _Handler:
        dingtalk_client = _Client()

        def __init__(self):
            self.texts: list[tuple[str, object]] = []

        def reply_text(self, text, message):
            self.texts.append((text, message))

        def reply_card(self, card_data, message):
            cards.append((card_data, message))
            return "card-1"

    class _Message:
        session_webhook = "https://example.invalid/webhook"
        sender_staff_id = "user-1"
    handler = _Handler()
    payload = ReplyPayload(text="done", image_paths=(str(image_path),))

    _SdkDingtalkRuntime._reply_payload(handler, _Message(), object(), payload)

    assert handler.texts[0][0] == "done"
    assert uploads[0][0] == b"image-bytes"
    assert cards[0][0]["contents"][-1]["images"] == ["media-1"]
