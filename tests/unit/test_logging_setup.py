import json
import logging

from mybot.app import logging_setup


def test_log_tool_event_writes_jsonl(tmp_path, monkeypatch):
    event_path = tmp_path / "tool-events.jsonl"
    monkeypatch.setattr(logging_setup, "_tool_audit_jsonl_path", event_path)
    logger = logging.getLogger("test.logging")

    logging_setup.log_tool_event(
        logger=logger,
        session_key="s1",
        agent_scope="main",
        tool_name="read_file",
        tool_use_id="t1",
        tool_input={"path": "a.txt"},
        status="success",
        duration_ms=1,
        result="hello",
    )

    data = json.loads(event_path.read_text(encoding="utf-8").splitlines()[0])
    assert data["tool_name"] == "read_file"
    assert data["result_preview"] == "hello"
    assert data["status"] == "success"
