import json
from pathlib import Path

from mybot.app.agents_analyzer import LLMAnalysisResult
from mybot.app import agents_init
from mybot.app.agents_init import (
    format_analysis_notice,
    has_auto_agents_markers,
    initialize_agents_file,
    initialize_agents_file_with_analysis,
    merge_facts,
    refresh_agents_file,
    refresh_agents_file_with_analysis,
    scan_project_facts,
    upsert_agents_file,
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
    assert "## Workflows" in text
    assert "`npm test`" in text
    assert "`npm build`" in text
    assert "`npm dev`" in text


def test_scan_project_facts_discovers_richer_fallback_context(tmp_path: Path):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    (workdir / "package.json").write_text(
        json.dumps(
            {
                "dependencies": {"react": "latest", "vite": "latest"},
                "scripts": {
                    "dev": "vite --host 0.0.0.0",
                    "test": "vitest run",
                    "typecheck": "tsc --noEmit",
                    "format": "prettier --write .",
                },
            }
        ),
        encoding="utf-8",
    )
    (workdir / "pnpm-lock.yaml").write_text("lock", encoding="utf-8")
    (workdir / "vite.config.ts").write_text("export default {}", encoding="utf-8")
    (workdir / ".env.example").write_text("API_URL=", encoding="utf-8")
    (workdir / "frontend" / "src").mkdir(parents=True)
    (workdir / "frontend" / "src" / "main.tsx").write_text("import React from 'react'", encoding="utf-8")
    (workdir / "tests").mkdir()
    (workdir / "node_modules").mkdir()
    (workdir / "node_modules" / "ignored.test.ts").write_text("ignored", encoding="utf-8")

    facts = scan_project_facts(workdir)
    text = agents_init.render_agents_markdown(facts)

    assert facts.commands["dev"].startswith("pnpm dev")
    assert facts.commands["typecheck"].startswith("pnpm typecheck")
    assert "frontend/src/main.tsx" in facts.entry_points
    assert ".env.example" in facts.env_files
    assert any("Vite" in note for note in facts.framework_notes)
    assert any("React" in note for note in facts.framework_notes)
    assert "node_modules" not in text
    assert "Typecheck" in text
    assert "Likely entry points" in text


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


def test_scan_project_facts_detects_python_tools_and_entry_points(tmp_path: Path):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    (workdir / "pyproject.toml").write_text("[tool.pytest.ini_options]\n[tool.ruff]\n[tool.mypy]\n", encoding="utf-8")
    (workdir / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
    (workdir / "backend").mkdir()
    (workdir / "backend" / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n", encoding="utf-8")

    facts = scan_project_facts(workdir)

    assert facts.commands["install"] == "pip install -r requirements.txt"
    assert facts.commands["lint"] == "ruff check ."
    assert facts.commands["typecheck"] == "mypy ."
    assert "backend/main.py" in facts.entry_points
    assert any("FastAPI" in note for note in facts.framework_notes)


def test_scan_project_facts_detects_backend_frontend_subproject_commands(tmp_path: Path):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    (workdir / "backend" / "app").mkdir(parents=True)
    (workdir / "backend" / "app" / "main.py").write_text("from fastapi import FastAPI\n", encoding="utf-8")
    (workdir / "backend" / "requirements.txt").write_text("fastapi\npytest\n", encoding="utf-8")
    (workdir / "backend" / "tests").mkdir()
    (workdir / "frontend").mkdir()
    (workdir / "frontend" / "package.json").write_text(
        json.dumps({"scripts": {"dev": "vite", "build": "vite build"}}),
        encoding="utf-8",
    )

    facts = scan_project_facts(workdir)
    text = agents_init.render_agents_markdown(facts)

    assert facts.commands["backend_install"] == "cd backend && pip install -r requirements.txt"
    assert facts.commands["backend_test"] == "cd backend && pytest"
    assert facts.commands["backend_dev"].startswith("cd backend && uvicorn")
    assert facts.commands["frontend_install"] == "cd frontend && npm install"
    assert facts.commands["frontend_dev"] == "cd frontend && npm run dev"
    assert facts.commands["frontend_build"] == "cd frontend && npm run build"
    assert "Backend dev server" in text
    assert "Frontend build" in text
    assert "- Install: `pip install -r requirements.txt`" not in text
    assert "- Test: `pytest`" not in text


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
    assert "## Workflows" in text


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
        "<!-- AUTO:START architecture -->\nold\n<!-- AUTO:END architecture -->\n\n"
        "## Workflows\n"
        "<!-- AUTO:START workflows -->\nold\n<!-- AUTO:END workflows -->\n\n"
        "## Manual Notes\n"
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


def test_upsert_agents_file_creates_or_refreshes(tmp_path: Path):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    (workdir / "package.json").write_text(
        json.dumps({"scripts": {"test": "vitest", "lint": "eslint ."}}),
        encoding="utf-8",
    )

    created = upsert_agents_file(workdir)
    refreshed = upsert_agents_file(workdir)

    assert created.action == "created"
    assert refreshed.action == "refreshed"
    assert "`npm test`" in refreshed.content


def test_upsert_agents_file_blocks_unmarked_existing_file(tmp_path: Path):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    path = workdir / "AGENTS.md"
    path.write_text("manual only", encoding="utf-8")

    result = upsert_agents_file(workdir)

    assert result.action == "blocked"
    assert result.reason == "missing_markers"
    assert path.read_text(encoding="utf-8") == "manual only"


def test_initialize_agents_file_with_analysis_reports_skipped_deep_analysis(tmp_path: Path):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    (workdir / "package.json").write_text(json.dumps({"scripts": {"test": "vitest"}}), encoding="utf-8")

    result = initialize_agents_file_with_analysis(workdir, settings=object(), client=None, tool_handlers={}, tools=[])

    assert result.analysis_status == "skipped"
    assert result.analysis_reason == "missing_client"
    assert "Deep analysis skipped: missing_client" in format_analysis_notice(result.analysis_status, result.analysis_reason)


def test_merge_facts_prefers_llm_result():
    base = scan_project_facts(Path("."))
    llm = LLMAnalysisResult(
        project_overview="- Analyzed summary",
        commands="### Backend\n```bash\npytest -q\n```",
        architecture="### Backend\n- **main.py** - app entry point",
        workflows="- Run `pytest -q` after backend changes.",
    )

    merged = merge_facts(base, llm)

    assert merged.project_overview == "- Analyzed summary"
    assert merged.commands_raw.startswith("### Backend")
    assert merged.architecture_raw.startswith("### Backend")
    assert merged.workflows_raw.startswith("- Run")


def test_merge_facts_ignores_empty_llm_sections():
    base = scan_project_facts(Path("."))
    llm = LLMAnalysisResult(
        project_overview="- Analyzed summary",
        commands="```bash\n",
        architecture="",
        workflows="- Keep changes focused.",
    )

    merged = merge_facts(base, llm)

    assert merged.project_overview == "- Analyzed summary"
    assert merged.commands_raw == ""
    assert merged.architecture_raw == ""
    assert merged.workflows_raw == "- Keep changes focused."


def test_merge_facts_adds_missing_key_fallback_commands():
    base = scan_project_facts(Path("."))
    commands = dict(base.commands)
    commands["backend_test"] = "cd backend && pytest"
    commands["frontend_build"] = "cd frontend && npm run build"
    base = agents_init.ProjectFacts(
        project_type=base.project_type,
        primary_stack=base.primary_stack,
        main_directories=base.main_directories,
        commands=commands,
        structure_notes=base.structure_notes,
        verification_guidance=base.verification_guidance,
        constraints=base.constraints,
        package_managers=base.package_managers,
        config_files=base.config_files,
        env_files=base.env_files,
        entry_points=base.entry_points,
        test_locations=base.test_locations,
        framework_notes=base.framework_notes,
    )
    llm = LLMAnalysisResult(commands="- Backend dev server: `cd backend && uvicorn app.main:app --reload`")

    merged = merge_facts(base, llm)

    assert "cd backend && pytest" in merged.commands_raw
    assert "cd frontend && npm run build" in merged.commands_raw


def test_merge_facts_does_not_duplicate_commands_present_without_cd_prefix():
    base = scan_project_facts(Path("."))
    commands = dict(base.commands)
    commands["backend_dev"] = "cd backend && uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
    commands["frontend_dev"] = "cd frontend && npm run dev"
    base = agents_init.ProjectFacts(
        project_type=base.project_type,
        primary_stack=base.primary_stack,
        main_directories=base.main_directories,
        commands=commands,
        structure_notes=base.structure_notes,
        verification_guidance=base.verification_guidance,
        constraints=base.constraints,
        package_managers=base.package_managers,
        config_files=base.config_files,
        env_files=base.env_files,
        entry_points=base.entry_points,
        test_locations=base.test_locations,
        framework_notes=base.framework_notes,
    )
    llm = LLMAnalysisResult(commands="```bash\ncd backend\nuvicorn app.main:app --reload --host 127.0.0.1 --port 8000\ncd ../frontend\nnpm run dev\n```")

    merged = merge_facts(base, llm)

    assert merged.commands_raw.count("Backend dev server") == 0
    assert merged.commands_raw.count("Frontend dev server") == 0


def test_initialize_agents_file_with_analysis_uses_llm_result(tmp_path: Path, monkeypatch):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    (workdir / "frontend").mkdir()
    (workdir / "backend").mkdir()

    monkeypatch.setattr(
        agents_init,
        "analyze_codebase_safe",
        lambda **kwargs: LLMAnalysisResult(
            project_overview="- Analyzed summary",
            commands="### Backend\n```bash\npytest\n```\n\n### Frontend\n```bash\npnpm build\n```",
            architecture="### Backend (`backend/`)\n- **main.py** - backend API service\n\n### Frontend (`frontend/`)\n- **App.vue** - frontend shell",
            workflows="- Keep frontend and backend changes scoped.\n- Run `pytest` for backend changes.",
            status="completed",
        ),
    )

    result = initialize_agents_file_with_analysis(workdir, settings=object(), client=object(), tool_handlers={}, tools=[])

    assert result.created is True
    text = result.path.read_text(encoding="utf-8")
    assert "Analyzed summary" in text
    assert "## Commands" in text
    assert "## Architecture" in text
    assert "Keep frontend and backend changes scoped." in text
    assert result.analysis_status == "completed"


def test_refresh_agents_file_with_analysis_updates_llm_sections(tmp_path: Path, monkeypatch):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    (workdir / "AGENTS.md").write_text(
        "# AGENTS.md\n\n"
        "## Project Overview\n<!-- AUTO:START overview -->\nold\n<!-- AUTO:END overview -->\n\n"
        "## Commands\n<!-- AUTO:START commands -->\nold\n<!-- AUTO:END commands -->\n\n"
        "## Architecture\n<!-- AUTO:START architecture -->\nold\n<!-- AUTO:END architecture -->\n\n"
        "## Workflows\n<!-- AUTO:START workflows -->\nold\n<!-- AUTO:END workflows -->\n\n"
        "## Manual Notes\n<!-- MANUAL -->\n- keep me\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        agents_init,
        "analyze_codebase_safe",
        lambda **kwargs: LLMAnalysisResult(
            project_overview="- Analyzed summary",
            commands="### Backend\n```bash\npytest\n```",
            architecture="### Backend (`backend/`)\n- **main.py** - backend API service",
            workflows="- Keep changes small.\n- Run `pytest` after backend changes.",
            status="completed",
        ),
    )

    result = refresh_agents_file_with_analysis(workdir, settings=object(), client=object(), tool_handlers={}, tools=[])

    assert result.updated is True
    text = (workdir / "AGENTS.md").read_text(encoding="utf-8")
    assert "Analyzed summary" in text
    assert "pytest" in text
    assert "- keep me" in text


def test_refresh_agents_file_with_analysis_keeps_current_file_when_analysis_empty(tmp_path: Path, monkeypatch):
    workdir = tmp_path / "workspace"
    workdir.mkdir()
    path = workdir / "AGENTS.md"
    path.write_text(
        "# AGENTS.md\n\n"
        "## Project Overview\n<!-- AUTO:START overview -->\n- good overview\n<!-- AUTO:END overview -->\n\n"
        "## Commands\n<!-- AUTO:START commands -->\n- good command\n<!-- AUTO:END commands -->\n\n"
        "## Architecture\n<!-- AUTO:START architecture -->\n- good architecture\n<!-- AUTO:END architecture -->\n\n"
        "## Workflows\n<!-- AUTO:START workflows -->\n- good workflow\n<!-- AUTO:END workflows -->\n\n"
        "## Manual Notes\n<!-- MANUAL -->\n- keep me\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        agents_init,
        "analyze_codebase_safe",
        lambda **kwargs: LLMAnalysisResult(status="empty", reason="no_supported_sections"),
    )

    result = refresh_agents_file_with_analysis(workdir, settings=object(), client=object(), tool_handlers={"read_file": object()}, tools=[{"name": "read_file"}])

    assert result.updated is False
    assert result.reason == "analysis_empty"
    assert path.read_text(encoding="utf-8") == result.content
    assert "good command" in path.read_text(encoding="utf-8")
