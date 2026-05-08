import json
from pathlib import Path

from mybot.app.agents_analyzer import LLMAnalysisResult
from mybot.app import agents_init
from mybot.app.agents_init import (
    has_auto_agents_markers,
    initialize_agents_file,
    initialize_agents_file_with_analysis,
    merge_facts,
    refresh_agents_file,
    refresh_agents_file_with_analysis,
    scan_project_facts,
)


def test_initialize_agents_file_creates_minimal_project_specific_file(tmp_path: Path):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    (workdir / "package.json").write_text(
        json.dumps({"scripts": {"test": "vitest", "build": "vite build", "dev": "vite"}}),
        encoding="utf-8",
    )
    (workdir / "src").mkdir()
    (workdir / "tests").mkdir()

    result = initialize_agents_file(workdir)

    assert result.created is True
    assert result.path == workdir / "AGENTS.md"
    text = result.path.read_text(encoding="utf-8")
    assert has_auto_agents_markers(text) is True
    assert "Node.js project" in text
    assert "`src/`" in text
    assert "`tests/`" in text
    assert "## Architecture" in text
    assert "## Verification Guidance" in text
    assert "## Gotchas" in text
    assert "`npm test`" in text
    assert "`npm build`" in text
    assert "`npm dev`" in text


def test_initialize_agents_file_does_not_overwrite_existing_file(tmp_path: Path):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    existing = workdir / "AGENTS.md"
    existing.write_text("custom", encoding="utf-8")

    result = initialize_agents_file(workdir)

    assert result.created is False
    assert result.reason == "exists"
    assert existing.read_text(encoding="utf-8") == "custom"


def test_scan_project_facts_detects_python_project(tmp_path: Path):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    (workdir / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
    (workdir / "tests").mkdir()

    facts = scan_project_facts(workdir)

    assert facts.project_type == "Python project"
    assert "Python" in facts.primary_stack
    assert facts.commands["test"] == "pytest"
    assert any("pytest" in line for line in facts.verification_guidance)


def test_scan_project_facts_reads_makefile_and_readme(tmp_path: Path):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    (workdir / "Makefile").write_text("test:\n\tpytest\nlint:\n\truff check .\n", encoding="utf-8")
    (workdir / "README.md").write_text(
        "# Demo\n\n- `services/` - backend services\n- `frontend/` - web app\n\nmake test\n",
        encoding="utf-8",
    )
    (workdir / "services").mkdir()
    (workdir / "frontend").mkdir()

    facts = scan_project_facts(workdir)

    assert facts.commands["test"] == "make test"
    assert facts.commands["lint"] == "make lint"
    assert any("backend services" in line for line in facts.structure_notes)
    assert any("frontend-focused" in line for line in facts.verification_guidance)


def test_refresh_agents_file_updates_only_auto_sections(tmp_path: Path):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    (workdir / "package.json").write_text(
        json.dumps({"scripts": {"test": "vitest", "build": "vite build"}}),
        encoding="utf-8",
    )
    init_result = initialize_agents_file(workdir)
    original = init_result.path.read_text(encoding="utf-8")
    customized = original.replace(
        "- Add generated directories, protected files, or compatibility rules here.",
        "- Do not edit generated code.",
    )
    init_result.path.write_text(customized, encoding="utf-8")
    (workdir / "pnpm-lock.yaml").write_text("lock", encoding="utf-8")

    result = refresh_agents_file(workdir)

    assert result.updated is True
    text = init_result.path.read_text(encoding="utf-8")
    assert "`pnpm install`" in text
    assert "## Verification Guidance" in text
    assert "- Do not edit generated code." not in text


def test_refresh_agents_file_updates_new_auto_sections(tmp_path: Path):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    (workdir / "package.json").write_text(
        json.dumps({"scripts": {"test": "vitest", "lint": "eslint ."}}),
        encoding="utf-8",
    )
    path = workdir / "AGENTS.md"
    path.write_text(
        "# AGENTS.md\n\n"
        "## Project Overview\n"
        "<!-- AUTO:START overview -->\nold\n<!-- AUTO:END overview -->\n\n"
        "## Commands\n"
        "<!-- AUTO:START commands -->\nold\n<!-- AUTO:END commands -->\n\n"
        "## Architecture\n"
        "<!-- AUTO:START structure -->\nold\n<!-- AUTO:END structure -->\n\n"
        "## Domain Concepts\n"
        "<!-- AUTO:START domain -->\nold\n<!-- AUTO:END domain -->\n\n"
        "## API Conventions\n"
        "<!-- AUTO:START api -->\nold\n<!-- AUTO:END api -->\n\n"
        "## Testing\n"
        "<!-- AUTO:START testing -->\nold\n<!-- AUTO:END testing -->\n\n"
        "## Conventions\n"
        "<!-- AUTO:START conventions -->\nold\n<!-- AUTO:END conventions -->\n\n"
        "## Gotchas\n"
        "<!-- AUTO:START constraints -->\nold\n<!-- AUTO:END constraints -->\n\n"
        "## Verification Guidance\n"
        "<!-- AUTO:START verification -->\nold\n<!-- AUTO:END verification -->\n\n"
        "## Additional Rules\n"
        "<!-- MANUAL -->\n- keep me\n",
        encoding="utf-8",
    )

    result = refresh_agents_file(workdir)

    assert result.updated is True
    text = path.read_text(encoding="utf-8")
    assert "`npm test`" in text
    assert "`npm lint`" in text
    assert "- keep me" in text


def test_refresh_agents_file_requires_existing_file(tmp_path: Path):
    workdir = tmp_path / "workspace"
    workdir.mkdir()

    result = refresh_agents_file(workdir)

    assert result.updated is False
    assert result.reason == "missing"


def test_refresh_agents_file_requires_auto_markers(tmp_path: Path):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    (workdir / "AGENTS.md").write_text("manual only", encoding="utf-8")

    result = refresh_agents_file(workdir)

    assert result.updated is False
    assert result.reason == "missing_markers"


def test_merge_facts_prefers_llm_result():
    base = scan_project_facts(Path("."))
    llm = LLMAnalysisResult(
        project_summary="Analyzed summary",
        commands_raw="### Backend\n```bash\npytest -q\n```",
        architecture_raw="### Backend\n- **main.py** - app entry point",
        domain_concepts=["Orders have multiple states."],
        api_conventions=["Responses use an envelope."],
        testing_patterns=["Use pytest fixtures."],
        conventions=["Keep changes small."],
        gotchas=["Do not edit generated files."],
        verification_guidance=["Run `pytest -q` after backend changes."],
    )

    merged = merge_facts(base, llm)

    assert merged.project_summary == "Analyzed summary"
    assert merged.commands_raw.startswith("### Backend")
    assert merged.architecture_raw.startswith("### Backend")
    assert merged.api_conventions == ["Responses use an envelope."]


def test_initialize_agents_file_with_analysis_uses_llm_result(tmp_path: Path, monkeypatch):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    (workdir / "frontend").mkdir()
    (workdir / "backend").mkdir()

    monkeypatch.setattr(
        agents_init,
        "analyze_codebase_safe",
        lambda **kwargs: LLMAnalysisResult(
            project_summary="Analyzed summary",
            commands_raw="### Backend\n```bash\npytest\n```\n\n### Frontend\n```bash\npnpm build\n```",
            architecture_raw="### Backend (`backend/`)\n- **main.py** - backend API service\n\n### Frontend (`frontend/`)\n- **App.vue** - frontend shell",
            domain_concepts=["Orders have a lifecycle."],
            api_conventions=["Responses use an envelope."],
            testing_patterns=["Use pytest fixtures."],
            conventions=["Keep frontend and backend changes scoped."],
            gotchas=["Do not edit generated files."],
            verification_guidance=["Run `pytest` for backend changes."],
        ),
    )

    result = initialize_agents_file_with_analysis(workdir, settings=object(), client=object(), tool_handlers={}, tools=[])

    assert result.created is True
    text = result.path.read_text(encoding="utf-8")
    assert "Analyzed summary" in text
    assert "## Commands" in text
    assert "## Architecture" in text
    assert "Orders have a lifecycle." in text
    assert "Responses use an envelope." in text
    assert "Use pytest fixtures." in text
    assert "Keep frontend and backend changes scoped." in text


def test_refresh_agents_file_with_analysis_updates_llm_sections(tmp_path: Path, monkeypatch):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    (workdir / "AGENTS.md").write_text(
        "# AGENTS.md\n\n"
        "## Project Overview\n<!-- AUTO:START overview -->\nold\n<!-- AUTO:END overview -->\n\n"
        "## Commands\n<!-- AUTO:START commands -->\nold\n<!-- AUTO:END commands -->\n\n"
        "## Architecture\n<!-- AUTO:START structure -->\nold\n<!-- AUTO:END structure -->\n\n"
        "## Domain Concepts\n<!-- AUTO:START domain -->\nold\n<!-- AUTO:END domain -->\n\n"
        "## API Conventions\n<!-- AUTO:START api -->\nold\n<!-- AUTO:END api -->\n\n"
        "## Testing\n<!-- AUTO:START testing -->\nold\n<!-- AUTO:END testing -->\n\n"
        "## Conventions\n<!-- AUTO:START conventions -->\nold\n<!-- AUTO:END conventions -->\n\n"
        "## Gotchas\n<!-- AUTO:START constraints -->\nold\n<!-- AUTO:END constraints -->\n\n"
        "## Verification Guidance\n<!-- AUTO:START verification -->\nold\n<!-- AUTO:END verification -->\n\n"
        "## Additional Rules\n<!-- MANUAL -->\n- keep me\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        agents_init,
        "analyze_codebase_safe",
        lambda **kwargs: LLMAnalysisResult(
            project_summary="Analyzed summary",
            commands_raw="### Backend\n```bash\npytest\n```",
            architecture_raw="### Backend (`backend/`)\n- **main.py** - backend API service",
            domain_concepts=["Orders have a lifecycle."],
            api_conventions=["Responses use an envelope."],
            testing_patterns=["Use pytest fixtures."],
            conventions=["Keep changes small."],
            gotchas=["Do not edit generated files."],
            verification_guidance=["Run `pytest` after backend changes."],
        ),
    )

    result = refresh_agents_file_with_analysis(workdir, settings=object(), client=object(), tool_handlers={}, tools=[])

    assert result.updated is True
    text = (workdir / "AGENTS.md").read_text(encoding="utf-8")
    assert "Analyzed summary" in text
    assert "pytest" in text
    assert "- keep me" in text
