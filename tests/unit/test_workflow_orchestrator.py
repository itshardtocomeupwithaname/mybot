from pathlib import Path
import json

from mybot.sessions import Session
from mybot.workflow.models import STAGE_ORDER
from mybot.workflow.orchestrator import WorkflowError, WorkflowOrchestrator
from mybot.workflow.store import list_events, load_pending_confirmation, load_run
from mybot.workflow.store import load_skill_draft
from tests.helpers import FakeLLMClient, text_response


def test_workflow_start_runs_clarify_when_no_skill_suggestion(tmp_path: Path):
    session = Session.empty("wf-1")
    orchestrator = WorkflowOrchestrator(workdir=tmp_path)

    run = orchestrator.start(session, "文章详情页新增字数统计")

    assert run.current_stage == "clarify"
    assert run.status == "waiting_human"
    assert run.stages["clarify"].status == "waiting_human"
    assert run.stages["clarify"].output["requirement_dsl"]["goal"] == "文章详情页新增字数统计"
    assert load_pending_confirmation(session).type == "workflow_stage"
    assert [event.type for event in list_events(session)] == [
        "run.created",
        "skill.matched",
        "stage.started",
        "stage.output_proposed",
    ]


def test_workflow_persists_run_events_and_artifacts(tmp_path: Path):
    session = Session.empty("wf-1")
    orchestrator = WorkflowOrchestrator(workdir=tmp_path)

    run = orchestrator.start(session, "文章详情页新增字数统计")

    root = tmp_path / "runs" / run.run_id
    workflow = json.loads((root / "workflow.json").read_text(encoding="utf-8"))
    events = [json.loads(line) for line in (root / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    clarify = json.loads((root / "artifacts" / "clarify.json").read_text(encoding="utf-8"))

    assert workflow["run_id"] == run.run_id
    assert [event["type"] for event in events] == ["run.created", "skill.matched", "stage.started", "stage.output_proposed"]
    assert clarify["requirement_dsl"] == {"goal": "文章详情页新增字数统计"}


def test_workflow_uses_structured_llm_artifact_for_clarify(tmp_path: Path):
    session = Session.empty("wf-1")
    client = FakeLLMClient(
        responses=[
            text_response(
                '{"requirement_dsl":{"feature":"word count"},"questions":["展示在哪里？"],"assumptions":[],"acceptance_criteria":["显示字数"],"risks":[],"matched_skills":[]}'
            )
        ]
    )
    orchestrator = WorkflowOrchestrator(workdir=tmp_path, client=client, model_id="fake-model")

    run = orchestrator.start(session, "文章详情页新增字数统计")

    assert run.stages["clarify"].output["requirement_dsl"] == {"feature": "word count"}
    assert run.stages["clarify"].output["questions"] == ["展示在哪里？"]
    assert client.create_calls


def test_workflow_falls_back_to_placeholder_when_llm_artifact_fails(tmp_path: Path):
    session = Session.empty("wf-1")
    client = FakeLLMClient(responses=[])
    orchestrator = WorkflowOrchestrator(workdir=tmp_path, client=client, model_id="fake-model")

    run = orchestrator.start(session, "文章详情页新增字数统计")

    assert run.stages["clarify"].output["requirement_dsl"] == {"goal": "文章详情页新增字数统计"}


def test_ok_approves_and_runs_next_stage(tmp_path: Path):
    session = Session.empty("wf-1")
    orchestrator = WorkflowOrchestrator(workdir=tmp_path)
    orchestrator.start(session, "文章详情页新增字数统计")

    run = orchestrator.ok(session)

    assert run.stages["clarify"].status == "completed"
    assert run.current_stage == "plan"
    assert run.stages["plan"].status == "waiting_human"
    assert run.stages["plan"].output["implementation_plan"]


def test_change_marks_downstream_stale_then_reruns_current_stage(tmp_path: Path):
    session = Session.empty("wf-1")
    orchestrator = WorkflowOrchestrator(workdir=tmp_path)
    orchestrator.start(session, "文章详情页新增字数统计")
    orchestrator.ok(session)

    run = orchestrator.change(session, "不要改后端")

    assert run.current_stage == "plan"
    assert run.stages["plan"].status == "waiting_human"
    assert run.stages["code"].status == "stale"
    assert run.stages["test"].status == "stale"
    assert run.stages["submit"].status == "stale"
    assert any(event.type == "stage.revised" and event.stage == "plan" for event in list_events(session))


def test_replay_from_code_marks_code_and_downstream_stale(tmp_path: Path):
    session = Session.empty("wf-1")
    orchestrator = WorkflowOrchestrator(workdir=tmp_path)
    orchestrator.start(session, "文章详情页新增字数统计")
    orchestrator.ok(session)

    run = orchestrator.replay(session, "code")

    assert run.current_stage == "code"
    assert run.stages["clarify"].status == "completed"
    assert run.stages["plan"].status == "waiting_human"
    assert run.stages["code"].status == "waiting_human"
    assert run.stages["test"].status == "stale"
    assert run.stages["submit"].status == "stale"


def test_cannot_ok_interrupted_stage(tmp_path: Path):
    session = Session.empty("wf-1")
    orchestrator = WorkflowOrchestrator(workdir=tmp_path)
    orchestrator.start(session, "文章详情页新增字数统计")
    orchestrator.interrupt(session)

    try:
        orchestrator.ok(session)
        assert False, "expected WorkflowError"
    except WorkflowError as exc:
        assert "cannot approve" in str(exc)


def test_cancel_clears_active_workflow(tmp_path: Path):
    session = Session.empty("wf-1")
    orchestrator = WorkflowOrchestrator(workdir=tmp_path)
    orchestrator.start(session, "文章详情页新增字数统计")

    cancelled = orchestrator.cancel(session)

    assert cancelled is not None
    assert load_run(session) is None
    assert load_pending_confirmation(session) is None
    assert any(event.type == "run.cancelled" for event in list_events(session))


def test_skill_suggestion_ok_creates_draft_then_ok_saves_skill(tmp_path: Path):
    session = Session.empty("wf-1")
    orchestrator = WorkflowOrchestrator(workdir=tmp_path)

    run = orchestrator.start(session, "文章支持置顶，首页优先展示")

    assert load_pending_confirmation(session).type == "skill_suggestion"
    run = orchestrator.ok(session)
    draft = load_skill_draft(session)
    assert draft is not None
    assert draft.name.startswith("pattern-")
    assert load_pending_confirmation(session).type == "skill_draft"

    run = orchestrator.ok(session)

    assert (tmp_path / "skills" / draft.name / "SKILL.md").is_file()
    assert load_skill_draft(session) is None
    assert run.current_stage == "clarify"
    assert run.stages["clarify"].status == "waiting_human"
    assert draft.name in run.matched_skills


def test_skill_draft_change_appends_human_guidance(tmp_path: Path):
    session = Session.empty("wf-1")
    orchestrator = WorkflowOrchestrator(workdir=tmp_path)
    orchestrator.start(session, "文章支持置顶，首页优先展示")
    orchestrator.ok(session)

    orchestrator.change(session, "只允许作者置顶")

    draft = load_skill_draft(session)
    assert draft is not None
    assert "只允许作者置顶" in draft.content


def test_workflow_can_complete_all_stages(tmp_path: Path):
    session = Session.empty("wf-1")
    orchestrator = WorkflowOrchestrator(workdir=tmp_path)
    run = orchestrator.start(session, "文章详情页新增字数统计")

    for _stage in STAGE_ORDER:
        run = orchestrator.ok(session)

    assert run.status == "completed"
    assert load_pending_confirmation(session) is None
    assert all(run.stages[stage].status == "completed" for stage in STAGE_ORDER)


def test_code_stage_uses_agent_loop_when_dependencies_available(settings):
    session = Session.empty("wf-1")
    client = FakeLLMClient(responses=[text_response("implemented", input_tokens=3, output_tokens=2)])
    orchestrator = WorkflowOrchestrator(
        workdir=settings.workdir,
        client=client,
        model_id="fake-model",
        settings=settings,
        tool_handlers={},
        tools=[],
    )
    orchestrator.start(session, "文章详情页新增字数统计")
    orchestrator.ok(session)

    run = orchestrator.replay(session, "code")

    assert run.stages["code"].output["diff_summary"] == ["implemented"]
    assert any(event.type == "llm.usage_recorded" and event.stage == "code" for event in list_events(session))


def test_agent_stage_falls_back_when_agent_loop_fails(settings):
    session = Session.empty("wf-1")
    client = FakeLLMClient(responses=[])
    orchestrator = WorkflowOrchestrator(
        workdir=settings.workdir,
        client=client,
        model_id="fake-model",
        settings=settings,
        tool_handlers={},
        tools=[],
    )
    orchestrator.start(session, "文章详情页新增字数统计")
    orchestrator.ok(session)

    run = orchestrator.replay(session, "code")

    assert run.stages["code"].output["unresolved_items"]
    assert any(event.type == "stage.failed" and event.stage == "code" for event in list_events(session))
