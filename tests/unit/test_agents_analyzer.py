from mybot.app.agents_analyzer import _analysis_tool_subset, _unsupported_sections_reason, parse_analysis_response


def test_parse_analysis_response_extracts_sections():
    text = """
## PROJECT_OVERVIEW
- Frontend and backend application.

## COMMANDS
### Backend
```bash
pytest
```

## ARCHITECTURE
### Backend (`backend/`)
- **main.py** - backend API entry point

## WORKFLOWS
- Keep changes scoped to the relevant side.
- Do not edit generated files.
- Run `pytest` for backend changes.
"""

    result = parse_analysis_response(text)

    assert "Frontend and backend application." in result.project_overview
    assert "### Backend" in result.commands
    assert "main.py" in result.architecture
    assert "Do not edit generated files." in result.workflows


def test_parse_analysis_response_accepts_agents_md_headings():
    text = """
# AGENTS.md

## Project Overview
- Real project overview.

## Commands
- Test: `pytest`

## Architecture
- `src/` contains the app.

## Workflows
- Run focused tests first.

## Manual Notes
- Keep me out of auto parsing.
"""

    result = parse_analysis_response(text)

    assert "Real project overview" in result.project_overview
    assert "pytest" in result.commands
    assert "src/" in result.architecture
    assert "focused tests" in result.workflows
    assert "Manual Notes" not in result.workflows


def test_parse_analysis_response_accepts_synonym_headings():
    text = """
## Overview
- Summary.

## Development Commands
- Build: `npm run build`

## Repository Structure
- `frontend/` owns the UI.

## Conventions
- Do not edit generated output.
"""

    result = parse_analysis_response(text)

    assert "Summary" in result.project_overview
    assert "npm run build" in result.commands
    assert "frontend/" in result.architecture
    assert "generated output" in result.workflows


def test_parse_analysis_response_ignores_unsupported_headings():
    result = parse_analysis_response("## Notes\n- Not enough structure.")

    assert result.project_overview == ""
    assert result.commands == ""
    assert result.architecture == ""
    assert result.workflows == ""


def test_parse_analysis_response_accepts_decorated_and_bare_headings():
    text = """
### **1. Project Overview:**
- Decorated overview.

COMMANDS:
- Test: `pytest -q`

Architecture / Structure
- `src/` owns app code.

Workflows & Gotchas:
- Keep generated files untouched.
"""

    result = parse_analysis_response(text)

    assert "Decorated overview" in result.project_overview
    assert "pytest -q" in result.commands
    assert "src/" in result.architecture
    assert "generated files" in result.workflows


def test_parse_analysis_response_accepts_chinese_headings():
    text = """
## 项目概览
- 中文概览。

## 常用命令
- 测试：`pytest`

## 项目架构
- `src/` 是主代码。

## 工作流
- 先跑相关测试。
"""

    result = parse_analysis_response(text)

    assert "中文概览" in result.project_overview
    assert "pytest" in result.commands
    assert "src/" in result.architecture
    assert "相关测试" in result.workflows


def test_unsupported_sections_reason_includes_heading_diagnostics():
    reason = _unsupported_sections_reason("## Notes\n- Not enough structure.")

    assert "no_supported_sections" in reason
    assert '"Notes"' in reason


def test_unsupported_sections_reason_includes_response_preview():
    reason = _unsupported_sections_reason("I analyzed the repository but did not format the answer.")

    assert "no_supported_sections" in reason
    assert "response started with" in reason


def test_parse_analysis_response_repairs_key_fact_bullets_in_overview():
    text = """
## Project Overview
Created `AGENTS.md` (143 lines) at the project root. Key facts extracted:

- **Repo**: Sky Takeout — FastAPI backend + Vue frontend.
- **Backend commands** (run from `backend/`): `pytest`, `uvicorn app.main:app --reload`
- **Frontend commands** (run from `frontend/`): `npm install`, `npm run dev`, `npm run build`
- **Architecture**: Single-file backend in `backend/app/main.py`; single-file frontend in `frontend/src/App.vue`.
- **Conventions**: All responses wrapped in `ApiResponse(code=1, msg="success", data=...)`.
- **Gotchas**: No persistence; restart resets data.

## Commands

## Architecture

## Workflows
"""

    result = parse_analysis_response(text)

    assert "Created `AGENTS.md`" not in result.project_overview
    assert "Sky Takeout" in result.project_overview
    assert "Backend commands" in result.commands
    assert "npm run build" in result.commands
    assert "Single-file backend" in result.architecture
    assert "ApiResponse" in result.workflows
    assert "restart resets data" in result.workflows


def test_parse_analysis_response_strips_generated_file_log_and_internal_labels():
    text = """
## Project Overview
Created a comprehensive `AGENTS.md` at the project root (C:\\repo\\AGENTS.md, ~105 lines) covering:

- **PROJECT_OVERVIEW**: Sky Takeout is a FastAPI + Vue 3 admin panel.

## Commands
- COMMANDS: Backend dev server (`uvicorn app.main:app --reload` from `backend/`), tests (`pytest`).

## Architecture
- ARCHITECTURE: Single-file backend and monolithic `App.vue`.

## Workflows
- WORKFLOWS: No persistence on restart; guarded deletions.
"""

    result = parse_analysis_response(text)

    assert "Created a comprehensive" not in result.project_overview
    assert "PROJECT_OVERVIEW" not in result.project_overview
    assert "Sky Takeout" in result.project_overview
    assert "COMMANDS:" not in result.commands
    assert "Backend dev server" in result.commands
    assert "ARCHITECTURE:" not in result.architecture
    assert "Single-file backend" in result.architecture
    assert "WORKFLOWS:" not in result.workflows
    assert "guarded deletions" in result.workflows


def test_analysis_tool_subset_is_read_only():
    tools = [
        {"name": "glob"},
        {"name": "grep"},
        {"name": "read_file"},
        {"name": "write_file"},
        {"name": "apply_patch"},
        {"name": "bash"},
        {"name": "run_subagent"},
    ]
    handlers = {tool["name"]: object() for tool in tools}

    child_tools, child_handlers = _analysis_tool_subset(tools, handlers)

    assert [tool["name"] for tool in child_tools] == ["glob", "grep", "read_file"]
    assert set(child_handlers) == {"glob", "grep", "read_file"}


def test_parse_analysis_response_filters_low_value_analysis_inventory():
    text = """
## Project Overview
- FastAPI + Vue prototype.
- Current phase is a local in-memory prototype with plans for future MySQL integration.

## Commands
- Backend tests: `pytest`

## Architecture
- `backend/app/main.py` contains FastAPI routes.

## Workflows
- No existing AGENTS.md, CLAUDE.md, .cursorrules, .windsurfrules, or CI config found.
- No linting/formatting config exists — no `.eslintrc`, `ruff.toml`, `prettier`, or similar files were found.
- No persistence; server restart resets in-memory data.
"""

    result = parse_analysis_response(text)

    assert "FastAPI + Vue prototype" in result.project_overview
    assert "future MySQL" not in result.project_overview
    assert "No existing AGENTS.md" not in result.workflows
    assert "No linting" not in result.workflows
    assert "server restart resets" in result.workflows


def test_parse_analysis_response_rehomes_common_subsections():
    text = """
## Project Overview
This is the Sky Takeout project.

### Key Architecture
- Backend: FastAPI in `backend/app/main.py`.

### Entry Points & Files
- `frontend/src/App.vue` is monolithic.

## Commands
- Backend tests: `cd backend && pytest`

### API Conventions
- All endpoints return `ApiResponse`.

### Operational Notes
- In-memory data resets on restart.

## Architecture

## Workflows
"""

    result = parse_analysis_response(text)

    assert "Sky Takeout" in result.project_overview
    assert "Key Architecture" not in result.project_overview
    assert "FastAPI" in result.architecture
    assert "App.vue" in result.architecture
    assert "ApiResponse" in result.workflows
    assert "resets on restart" in result.workflows
    assert "ApiResponse" not in result.commands


def test_parse_analysis_response_normalizes_command_fences_and_redacts_secrets():
    text = """
## Project Overview
- Demo app.

## Commands
```
pytest
```

## Architecture
- `auth.py` has JWT_SECRET = `sky-takeout-dev-secret-change-me`.
- Secret: `another-hardcoded-secret`
- Default password is `123456`.
- Token value: `abcdef1234567890`
- Hardcoded employee list (admin/123456) in `auth.py` line 11.
- Default test credentials: `admin` / `123456`.
- Employee list credential: `admin/123456`.
- GET /api/admin/profile returns employee info.

## Workflows
- Keep the API response shape stable.
"""

    result = parse_analysis_response(text)

    assert "```bash" in result.commands
    assert result.commands.count("```bash") == 1
    assert result.commands.endswith("```")
    assert "sky-takeout-dev-secret-change-me" not in result.architecture
    assert "another-hardcoded-secret" not in result.architecture
    assert "abcdef1234567890" not in result.architecture
    assert "admin/123456" not in result.architecture
    assert "123456" not in result.architecture
    assert "/api/admin/profile" in result.architecture
    assert "line 11" not in result.architecture
    assert result.architecture.count("<redacted>") >= 4


def test_parse_analysis_response_preserves_existing_fence_language_and_paths():
    text = """
## Commands
```bash
pytest
```

## Architecture
- Hardcoded employee list in `backend/app/auth.py`.
"""

    result = parse_analysis_response(text)

    assert result.commands == "```bash\npytest\n```"
    assert "backend/app/auth.py" in result.architecture


def test_parse_analysis_response_removes_credentials_from_commands():
    text = """
## Commands
- Backend tests: `pytest`
- Default test credentials: `admin` / `123456`

## Workflows
- Default test credentials: `admin` / `123456`
"""

    result = parse_analysis_response(text)

    assert "Backend tests" in result.commands
    assert "credentials" not in result.commands.lower()
    assert "123456" not in result.workflows
    assert "<redacted>" in result.workflows


def test_parse_analysis_response_removes_empty_unclosed_fence():
    text = """
## COMMANDS
```

## ARCHITECTURE
- `src/` contains app code.
"""

    result = parse_analysis_response(text)

    assert result.commands == ""


def test_parse_analysis_response_redacts_credentials_in_overview_and_secret_quotes():
    text = """
## Project Overview
- Authentication uses a single built-in employee account (`admin`/`123456`).

## Workflows
- JWT secret is <redacted> as "sky-takeout-dev-secret-change-me" in `auth.py`.
"""

    result = parse_analysis_response(text)

    assert "123456" not in result.project_overview
    assert "admin / <redacted>" in result.project_overview
    assert "sky-takeout-dev-secret-change-me" not in result.workflows


def test_parse_analysis_response_removes_empty_supported_subheading():
    text = """
## Commands
- Backend tests: `pytest`
### Verification

## Workflows
- JWT secret is <redacted> as "sky-takeout-dev-secret-change-me" in `auth.py`.
"""

    result = parse_analysis_response(text)

    assert "Verification" not in result.commands
    assert "sky-takeout-dev-secret-change-me" not in result.workflows


def test_parse_analysis_response_infers_text_fence_for_directory_tree():
    text = """
## Architecture
```
repo/
├── backend/
└── frontend/
```
"""

    result = parse_analysis_response(text)

    assert result.architecture.startswith("```text")
    assert result.architecture.endswith("```")
