from pathlib import Path

from rich.console import Console

from mybot.cli.workflow_handlers import handle_workflow_command
from mybot.sessions import Session
from mybot.workflow.store import load_run
from tests.helpers import FakeLLMClient, text_response


def test_non_workflow_command_not_handled(tmp_path: Path):
    session = Session.empty("wf-1")
    console = Console(record=True)

    handled = handle_workflow_command("文章支持置顶", session=session, workdir=tmp_path, console=console)

    assert handled is False
    assert load_run(session) is None


def test_workflow_command_starts_workflow(tmp_path: Path):
    session = Session.empty("wf-1")
    console = Console(record=True)

    handled = handle_workflow_command("/workflow 文章详情页新增字数统计", session=session, workdir=tmp_path, console=console)

    assert handled is True
    assert load_run(session) is not None
    rendered = console.export_text()
    assert "Clarify Artifact" in rendered
    assert "Requirement Dsl" in rendered
    assert "┏" not in rendered


def test_workflow_handler_accepts_llm_client(tmp_path: Path):
    session = Session.empty("wf-1")
    console = Console(record=True)
    client = FakeLLMClient(
        responses=[
            text_response(
                '{"requirement_dsl":{"feature":"word count"},"questions":[],"assumptions":[],"acceptance_criteria":[],"risks":[],"matched_skills":[]}'
            )
        ]
    )

    handled = handle_workflow_command(
        "/workflow 文章详情页新增字数统计",
        session=session,
        workdir=tmp_path,
        console=console,
        client=client,
        model_id="fake-model",
    )

    assert handled is True
    assert load_run(session).stages["clarify"].output["requirement_dsl"] == {"feature": "word count"}


def test_ok_command_requires_active_workflow(tmp_path: Path):
    session = Session.empty("wf-1")
    console = Console(record=True)

    handled = handle_workflow_command("/ok", session=session, workdir=tmp_path, console=console)

    assert handled is True
    assert "no active workflow" in console.export_text()
