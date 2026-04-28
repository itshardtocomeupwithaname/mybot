from __future__ import annotations

import json

from mybot.message_router import MessageRouter, extract_last_assistant_text, make_session_key
from mybot.session import Session, SessionManager
from mybot.transports.base import IncomingMessage, ReplyPayload


def test_make_session_key_uses_private_sender_id():
    incoming = IncomingMessage(
        transport="dingtalk",
        conversation_id="conv-1",
        sender_id="user-1",
        text="hello",
        is_group=False,
    )

    assert make_session_key(incoming) == "dingtalk:private:user-1"


def test_make_session_key_uses_group_conversation_id():
    incoming = IncomingMessage(
        transport="dingtalk",
        conversation_id="conv-9",
        sender_id="user-1",
        text="hello",
        is_group=True,
        mentioned=True,
    )

    assert make_session_key(incoming) == "dingtalk:group:conv-9"


def test_router_rejects_unauthorized_user(settings, tmp_workdir):
    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=SessionManager(tmp_workdir),
        tool_handlers={},
        tools=[],
        allowed_users={"allowed-user"},
    )

    decision = router.inspect(
        IncomingMessage(
            transport="dingtalk",
            conversation_id="conv-1",
            sender_id="blocked-user",
            text="hello",
        )
    )

    assert decision.accepted is False
    assert decision.reply_text == "未授权访问。"


def test_router_ignores_group_message_without_mention_when_required(settings, tmp_workdir):
    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=SessionManager(tmp_workdir),
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
        require_at=True,
    )

    decision = router.inspect(
        IncomingMessage(
            transport="dingtalk",
            conversation_id="group-1",
            sender_id="user-1",
            text="hello",
            is_group=True,
            mentioned=False,
        )
    )

    assert decision.accepted is False
    assert decision.reply_text is None


def test_router_runs_agent_and_returns_last_assistant_text(settings, tmp_workdir):
    manager = SessionManager(tmp_workdir)

    def fake_run_agent(session, **_kwargs):
        session.messages.append(
            {
                "role": "assistant",
                "content": [{"type": "text", "text": "done remotely"}],
            }
        )

    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
        run_agent=fake_run_agent,
    )
    incoming = IncomingMessage(
        transport="dingtalk",
        conversation_id="conv-1",
        sender_id="user-1",
        text="打开浏览器",
    )

    reply = router.handle_message(incoming)
    session = manager.get_or_create("dingtalk:private:user-1")

    assert reply == ReplyPayload(text="done remotely", image_paths=())
    assert session.title == "打开浏览器"
    assert session.messages[0] == {"role": "user", "content": "打开浏览器"}
    assert session.messages[-1]["role"] == "assistant"


def test_router_extracts_screenshot_paths_from_tool_results(settings, tmp_workdir):
    manager = SessionManager(tmp_workdir)
    screenshot_dir = tmp_workdir / "artifacts" / "screenshots"
    screenshot_dir.mkdir(parents=True)
    first = screenshot_dir / "one.png"
    second = screenshot_dir / "two.png"
    first.write_bytes(b"one")
    second.write_bytes(b"two")

    def fake_run_agent(session, **_kwargs):
        session.messages.append(
            {
                "role": "assistant",
                "content": [{"type": "text", "text": "已完成，共 2 张截图。"}],
            }
        )
        session.messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "tool-1",
                        "content": json.dumps(
                            {
                                "ok": True,
                                "kind": "desktop.screenshot",
                                "path": "artifacts/screenshots/one.png",
                                "abs_path": str(first),
                            },
                            ensure_ascii=False,
                        ),
                    },
                    {
                        "type": "tool_result",
                        "tool_use_id": "tool-2",
                        "content": json.dumps(
                            {
                                "ok": True,
                                "kind": "desktop.screenshot",
                                "path": "artifacts/screenshots/two.png",
                                "abs_path": str(second),
                            },
                            ensure_ascii=False,
                        ),
                    },
                ],
            }
        )

    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
        run_agent=fake_run_agent,
        max_reply_images=5,
    )

    reply = router.handle_message(
        IncomingMessage(
            transport="dingtalk",
            conversation_id="conv-1",
            sender_id="user-1",
            text="连续截两张图",
        )
    )

    assert reply.text == "已完成，共 2 张截图。"
    assert reply.image_paths == (str(first), str(second))


def test_router_limits_returned_images_and_appends_notice(settings, tmp_workdir):
    manager = SessionManager(tmp_workdir)
    screenshot_dir = tmp_workdir / "artifacts" / "screenshots"
    screenshot_dir.mkdir(parents=True)
    image_paths = []
    for i in range(3):
        path = screenshot_dir / f"{i}.png"
        path.write_bytes(str(i).encode())
        image_paths.append(path)

    def fake_run_agent(session, **_kwargs):
        session.messages.append(
            {"role": "assistant", "content": [{"type": "text", "text": "已完成。"}]}
        )
        session.messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": f"tool-{idx}",
                        "content": json.dumps(
                            {
                                "ok": True,
                                "kind": "desktop.screenshot",
                                "path": f"artifacts/screenshots/{idx}.png",
                                "abs_path": str(path),
                            },
                            ensure_ascii=False,
                        ),
                    }
                    for idx, path in enumerate(image_paths)
                ],
            }
        )

    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
        run_agent=fake_run_agent,
        max_reply_images=2,
    )

    reply = router.handle_message(
        IncomingMessage(
            transport="dingtalk",
            conversation_id="conv-1",
            sender_id="user-1",
            text="连续截三张图",
        )
    )

    assert reply.image_paths == (str(image_paths[0]), str(image_paths[1]))
    assert "本轮生成了 3 张截图，已发送前 2 张" in (reply.text or "")


def test_extract_last_assistant_text_falls_back_when_empty():
    session = Session.empty("chat-1")
    session.messages.append({"role": "user", "content": "hi"})

    assert extract_last_assistant_text(session) == "已完成，但没有生成文本回复。"
