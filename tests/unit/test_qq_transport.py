from __future__ import annotations

import asyncio

from mybot.remote.service import _normalized_qq_config
from mybot.transports.base import ReplyPayload, text_reply
from mybot.transports.qq import QQTransport, _SdkQQRuntime, parse_qq_message


def test_normalized_qq_config_allows_empty_users_for_discovery(settings):
    settings = settings.__class__(
        **{
            **settings.__dict__,
            "server": {"enabled": True, "transport": "qq"},
            "transports": {
                "qq": {
                    "enabled": True,
                    "app_id": "appid",
                    "secret": "secret",
                    "allowed_users": [],
                }
            },
        }
    )

    cfg = _normalized_qq_config(settings)

    assert cfg["allowed_users"] == []
    assert cfg["allow_user_discovery"] is True


def test_normalized_qq_config_uses_server_defaults(settings):
    settings = settings.__class__(
        **{
            **settings.__dict__,
            "server": {"enabled": True, "transport": "qq"},
            "transports": {
                "qq": {
                    "enabled": True,
                    "app_id": "appid",
                    "secret": "secret",
                    "allowed_users": ["openid-1"],
                }
            },
        }
    )

    cfg = _normalized_qq_config(settings)

    assert cfg["max_reply_images"] == 5
    assert cfg["tool_event_mode"] == "start_and_finish"
    assert cfg["sandbox"] is True


def test_parse_qq_message_extracts_single_chat_fields():
    class _Author:
        user_openid = "openid-1"

    class _Message:
        id = "msg-1"
        author = _Author()
        content = " hello "

    incoming = parse_qq_message(_Message())

    assert incoming is not None
    assert incoming.transport == "qq"
    assert incoming.text == "hello"
    assert incoming.sender_id == "openid-1"
    assert incoming.conversation_id == "openid-1"
    assert incoming.is_group is False
    assert incoming.mentioned is True


def test_parse_qq_message_ignores_empty_text():
    incoming = parse_qq_message({"content": "", "author": {"user_openid": "openid-1"}})

    assert incoming is None


def test_qq_transport_uses_runtime_and_reply_callback():
    replies: list[ReplyPayload] = []

    class _FakeRuntime:
        def __init__(self, _config):
            pass

        def run(self, on_message):
            on_message(
                {"id": "msg-1", "content": "ping", "author": {"user_openid": "openid-1"}},
                replies.append,
            )

    seen: list[str] = []
    transport = QQTransport({"app_id": "appid", "secret": "secret"}, runtime_factory=_FakeRuntime)

    def handler(incoming, reply):
        seen.append(incoming.text)
        reply(text_reply("pong"))

    transport.run(handler)

    assert seen == ["ping"]
    assert replies == [ReplyPayload(text="pong", image_paths=())]


def test_reply_payload_sends_c2c_text():
    calls: list[dict] = []

    class _Api:
        def post_c2c_message(self, **kwargs):
            calls.append(kwargs)

    class _Client:
        api = _Api()

    message = {"id": "msg-1", "author": {"user_openid": "openid-1"}}
    payload = ReplyPayload(text="done")

    _SdkQQRuntime({})._reply_payload(_Client(), message, payload)

    assert calls == [
        {
            "openid": "openid-1",
            "msg_type": 0,
            "msg_id": "msg-1",
            "content": "done",
            "msg_seq": 1,
        }
    ]


def test_reply_payload_increments_msg_seq():
    calls: list[dict] = []

    class _Api:
        def post_c2c_message(self, **kwargs):
            calls.append(kwargs)

    class _Client:
        api = _Api()

    runtime = _SdkQQRuntime({})
    message = {"id": "msg-1", "author": {"user_openid": "openid-1"}}

    runtime._reply_payload(_Client(), message, ReplyPayload(text="one"))
    runtime._reply_payload(_Client(), message, ReplyPayload(text="two"))

    assert [call["msg_seq"] for call in calls] == [1, 2]


def test_reply_payload_msg_seq_restarts_for_new_incoming_message():
    calls: list[dict] = []

    class _Api:
        def post_c2c_message(self, **kwargs):
            calls.append(kwargs)

    class _Client:
        api = _Api()

    runtime = _SdkQQRuntime({})
    message1 = {"id": "msg-1", "author": {"user_openid": "openid-1"}}
    message2 = {"id": "msg-2", "author": {"user_openid": "openid-1"}}

    runtime._reply_payload(_Client(), message1, ReplyPayload(text="one"))
    runtime._reply_payload(_Client(), message1, ReplyPayload(text="two"))
    runtime._reply_payload(_Client(), message2, ReplyPayload(text="three"))

    assert [call["msg_seq"] for call in calls] == [1, 2, 1]


def test_reply_payload_uploads_and_sends_image(tmp_path):
    image = tmp_path / "screen.png"
    image.write_bytes(b"image-bytes")
    uploads: list[dict] = []
    sends: list[dict] = []

    class _Http:
        def request(self, route, json):
            uploads.append({"route": route, "json": json})
            return {"file_info": "media-1"}

    class _Api:
        _http = _Http()

        def post_c2c_message(self, **kwargs):
            sends.append(kwargs)

    class _Client:
        api = _Api()

    runtime = _SdkQQRuntime({})
    message = {"id": "msg-1", "author": {"user_openid": "openid-1"}}

    runtime._reply_payload(
        _Client(),
        message,
        ReplyPayload(text="done", image_paths=(str(image),)),
    )

    assert uploads[0]["json"]["openid"] == "openid-1"
    assert uploads[0]["json"]["file_type"] == 1
    assert uploads[0]["json"]["srv_send_msg"] is False
    assert uploads[0]["json"]["file_data"]
    assert sends == [
        {
            "openid": "openid-1",
            "msg_type": 7,
            "msg_id": "msg-1",
            "media": {"file_info": "media-1"},
            "msg_seq": 1,
        },
        {
            "openid": "openid-1",
            "msg_type": 0,
            "msg_id": "msg-1",
            "content": "done",
            "msg_seq": 2,
        },
    ]


def test_reply_payload_reports_missing_image():
    sends: list[dict] = []

    class _Api:
        def post_c2c_message(self, **kwargs):
            sends.append(kwargs)

    class _Client:
        api = _Api()

    runtime = _SdkQQRuntime({})
    message = {"id": "msg-1", "author": {"user_openid": "openid-1"}}

    runtime._reply_payload(
        _Client(),
        message,
        ReplyPayload(text="done", image_paths=("missing.png",)),
    )

    assert len(sends) == 1
    assert sends[0]["msg_type"] == 0
    assert "1" in sends[0]["content"]
    assert sends[0]["msg_seq"] == 1


def test_reply_payload_queue_preserves_order():
    async def _run():
        sends: list[str] = []

        class _Api:
            async def post_c2c_message(self, **kwargs):
                await asyncio.sleep(0)
                sends.append(kwargs["content"])

        class _Client:
            api = _Api()

        runtime = _SdkQQRuntime({})
        runtime._loop = asyncio.get_running_loop()
        runtime._outbound_queue = asyncio.Queue()
        sender = runtime._loop.create_task(runtime._run_outbound_sender())
        message = {"id": "msg-1", "author": {"user_openid": "openid-1"}}

        runtime._reply_payload(_Client(), message, ReplyPayload(text="tool start"))
        runtime._reply_payload(_Client(), message, ReplyPayload(text="tool finish"))
        runtime._reply_payload(_Client(), message, ReplyPayload(text="final"))

        await asyncio.sleep(0)
        await runtime._outbound_queue.join()
        sender.cancel()

        assert sends == ["tool start", "tool finish", "final"]

    asyncio.run(_run())
