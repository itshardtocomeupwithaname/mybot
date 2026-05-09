from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
import re
import tomllib

from mybot.app.agents_analyzer import LLMAnalysisResult, analyze_codebase_safe
from mybot.app.config import Settings
from mybot.llm.adapter import LLMClient


_IGNORED_SCAN_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    "coverage",
    ".next",
    ".nuxt",
    ".cache",
}

_COMMAND_ORDER = (
    "install",
    "backend_install",
    "frontend_install",
    "dev",
    "backend_dev",
    "frontend_dev",
    "start",
    "serve",
    "test",
    "backend_test",
    "frontend_test",
    "test:unit",
    "test:e2e",
    "coverage",
    "lint",
    "format",
    "typecheck",
    "check",
    "build",
    "frontend_build",
    "docker",
    "migrate",
    "seed",
)


@dataclass(frozen=True)
class ProjectFacts:
    project_type: str
    primary_stack: list[str]
    main_directories: list[str]
    commands: dict[str, str]
    structure_notes: list[str]
    verification_guidance: list[str]
    constraints: list[str]
    package_managers: list[str]
    config_files: list[str]
    env_files: list[str]
    entry_points: list[str]
    test_locations: list[str]
    framework_notes: list[str]
    project_overview: str = ""
    commands_raw: str = ""
    architecture_raw: str = ""
    workflows_raw: str = ""


@dataclass(frozen=True)
class AgentsInitResult:
    created: bool
    path: Path
    content: str
    reason: str
    analysis_status: str = "skipped"
    analysis_reason: str = ""


@dataclass(frozen=True)
class AgentsRefreshResult:
    updated: bool
    path: Path
    content: str
    reason: str
    analysis_status: str = "skipped"
    analysis_reason: str = ""


@dataclass(frozen=True)
class AgentsUpsertResult:
    action: str
    path: Path
    content: str
    reason: str
    analysis_status: str = "skipped"
    analysis_reason: str = ""


def upsert_agents_file(workdir: Path) -> AgentsUpsertResult:
    return upsert_agents_file_with_analysis(workdir)


def format_analysis_notice(status: str, reason: str = "") -> str:
    if status == "completed":
        return "Deep analysis completed."
    if status == "skipped":
        detail = f": {reason}" if reason else ""
        return f"Deep analysis skipped{detail}. Used deterministic project scan instead."
    if status == "failed":
        detail = f": {reason}" if reason else ""
        return f"Deep analysis failed{detail}. Used deterministic project scan instead."
    if status == "empty":
        detail = f": {reason}" if reason else ""
        return f"Deep analysis returned no usable content{detail}. Used deterministic project scan instead."
    return ""


def upsert_agents_file_with_analysis(
    workdir: Path,
    *,
    settings: Settings | None = None,
    client: LLMClient | None = None,
    tool_handlers: dict[str, object] | None = None,
    tools: list[dict[str, object]] | None = None,
) -> AgentsUpsertResult:
    root = Path(workdir).resolve()
    path = root / "AGENTS.md"
    if not path.exists():
        result = initialize_agents_file_with_analysis(
            root,
            settings=settings,
            client=client,
            tool_handlers=tool_handlers,
            tools=tools,
        )
        return AgentsUpsertResult(
            action="created",
            path=result.path,
            content=result.content,
            reason=result.reason,
            analysis_status=result.analysis_status,
            analysis_reason=result.analysis_reason,
        )
    if not path.is_file():
        return AgentsUpsertResult(action="blocked", path=path, content="", reason="not_file")

    current = path.read_text(encoding="utf-8")
    if not has_auto_agents_markers(current):
        return AgentsUpsertResult(action="blocked", path=path, content=current, reason="missing_markers")

    result = refresh_agents_file_with_analysis(
        root,
        settings=settings,
        client=client,
        tool_handlers=tool_handlers,
        tools=tools,
    )
    action = "refreshed" if result.updated else "blocked"
    return AgentsUpsertResult(
        action=action,
        path=result.path,
        content=result.content,
        reason=result.reason,
        analysis_status=result.analysis_status,
        analysis_reason=result.analysis_reason,
    )


def initialize_agents_file(workdir: Path) -> AgentsInitResult:
    return initialize_agents_file_with_analysis(workdir)


def initialize_agents_file_with_analysis(
    workdir: Path,
    *,
    settings: Settings | None = None,
    client: LLMClient | None = None,
    tool_handlers: dict[str, object] | None = None,
    tools: list[dict[str, object]] | None = None,
) -> AgentsInitResult:
    root = Path(workdir).resolve()
    path = root / "AGENTS.md"
    if path.exists():
        return AgentsInitResult(
            created=False,
            path=path,
            content=path.read_text(encoding="utf-8") if path.is_file() else "",
            reason="exists",
        )

    facts = scan_project_facts(root)
    llm_facts = LLMAnalysisResult()
    if settings is not None:
        llm_facts = analyze_codebase_safe(
            settings=settings,
            client=client,
            tool_handlers=tool_handlers,
            tools=tools,
        )
    content = render_agents_markdown(merge_facts(facts, llm_facts))
    path.write_text(content, encoding="utf-8")
    return AgentsInitResult(
        created=True,
        path=path,
        content=content,
        reason="created",
        analysis_status=llm_facts.status,
        analysis_reason=llm_facts.reason,
    )


def refresh_agents_file(workdir: Path) -> AgentsRefreshResult:
    return refresh_agents_file_with_analysis(workdir)


def refresh_agents_file_with_analysis(
    workdir: Path,
    *,
    settings: Settings | None = None,
    client: LLMClient | None = None,
    tool_handlers: dict[str, object] | None = None,
    tools: list[dict[str, object]] | None = None,
) -> AgentsRefreshResult:
    root = Path(workdir).resolve()
    path = root / "AGENTS.md"
    if not path.exists():
        return AgentsRefreshResult(updated=False, path=path, content="", reason="missing")
    if not path.is_file():
        return AgentsRefreshResult(updated=False, path=path, content="", reason="not_file")

    current = path.read_text(encoding="utf-8")
    if not has_auto_agents_markers(current):
        return AgentsRefreshResult(updated=False, path=path, content=current, reason="missing_markers")

    facts = scan_project_facts(root)
    llm_facts = LLMAnalysisResult()
    if settings is not None:
        llm_facts = analyze_codebase_safe(
            settings=settings,
            client=client,
            tool_handlers=tool_handlers,
            tools=tools,
        )
    refreshed = render_agents_markdown(merge_facts(facts, llm_facts))
    overview_block = _extract_auto_block(refreshed, "overview")
    commands_block = _extract_auto_block(refreshed, "commands")
    architecture_block = _extract_auto_block(refreshed, "architecture")
    workflows_block = _extract_auto_block(refreshed, "workflows")
    if llm_facts.status == "empty":
        return AgentsRefreshResult(
            updated=False,
            path=path,
            content=current,
            reason="analysis_empty",
            analysis_status=llm_facts.status,
            analysis_reason=llm_facts.reason,
        )
    updated = _replace_auto_block(current, "overview", overview_block)
    updated = _replace_auto_block(updated, "commands", commands_block)
    updated = _replace_auto_block(updated, "architecture", architecture_block)
    updated = _replace_auto_block(updated, "workflows", workflows_block)
    path.write_text(updated, encoding="utf-8")
    return AgentsRefreshResult(
        updated=True,
        path=path,
        content=updated,
        reason="refreshed",
        analysis_status=llm_facts.status,
        analysis_reason=llm_facts.reason,
    )


def scan_project_facts(workdir: Path) -> ProjectFacts:
    root = Path(workdir).resolve()
    package_json = root / "package.json"
    pyproject = root / "pyproject.toml"
    pnpm_workspace = root / "pnpm-workspace.yaml"
    go_mod = root / "go.mod"
    cargo_toml = root / "Cargo.toml"
    readme = root / "README.md"
    makefile = root / "Makefile"

    project_type = "Project"
    primary_stack: list[str] = []
    commands: dict[str, str] = {}
    structure_notes: list[str] = []
    verification_guidance: list[str] = []
    constraints: list[str] = []
    package_managers: list[str] = []

    if pnpm_workspace.is_file():
        project_type = "pnpm workspace monorepo"
        primary_stack.append("pnpm")
    elif package_json.is_file():
        project_type = "Node.js project"
    elif pyproject.is_file():
        project_type = "Python project"
    elif go_mod.is_file():
        project_type = "Go project"
    elif cargo_toml.is_file():
        project_type = "Rust project"

    if pyproject.is_file() and "Python" not in primary_stack:
        primary_stack.append("Python")
        package_managers.extend(_python_package_managers(root))
    if package_json.is_file() and "Node.js" not in primary_stack:
        primary_stack.append("Node.js")
        package_managers.append(_node_package_manager(root))
        commands.update(_commands_from_package_json(root))
    if pnpm_workspace.is_file() and "pnpm" not in primary_stack:
        primary_stack.append("pnpm")

    commands.update(_commands_from_makefile(root))
    commands.update(_commands_from_pyproject(root))
    _merge_missing_commands(commands, _commands_from_python_files(root))
    _merge_missing_commands(commands, _commands_from_subprojects(root))
    _merge_missing_commands(commands, _commands_from_docker(root))
    _merge_missing_commands(commands, _commands_from_readme(root))

    if pyproject.is_file() and (root / "tests").is_dir() and "test" not in commands:
        commands["test"] = "pytest"

    main_directories = [
        entry
        for entry in ("src", "tests", "test", "apps", "packages", "services", "frontend", "backend", "api", "app")
        if (root / entry).is_dir()
    ]

    config_files = _discover_config_files(root)
    env_files = _discover_env_files(root)
    entry_points = _discover_entry_points(root)
    test_locations = _discover_test_locations(root)
    framework_notes = _detect_framework_notes(root, config_files, entry_points)

    structure_notes.extend(_structure_notes_for_directories(main_directories))
    if readme.is_file():
        structure_notes.extend(_structure_notes_from_readme(readme))
    structure_notes.extend(_structure_notes_from_discovery(config_files, env_files, entry_points, test_locations, framework_notes))

    constraints.extend(_detect_constraints(root, main_directories))
    verification_guidance.extend(_build_verification_guidance(commands, main_directories, constraints, test_locations))

    return ProjectFacts(
        project_type=project_type,
        primary_stack=primary_stack,
        main_directories=main_directories,
        commands=commands,
        structure_notes=_dedupe(structure_notes),
        verification_guidance=_dedupe(verification_guidance),
        constraints=_dedupe(constraints),
        package_managers=_dedupe(package_managers),
        config_files=_dedupe(config_files),
        env_files=_dedupe(env_files),
        entry_points=_dedupe(entry_points),
        test_locations=_dedupe(test_locations),
        framework_notes=_dedupe(framework_notes),
    )


def merge_facts(base: ProjectFacts, llm: LLMAnalysisResult) -> ProjectFacts:
    llm_commands = _merge_command_blocks(llm.commands, base.commands)
    return ProjectFacts(
        project_type=base.project_type,
        primary_stack=base.primary_stack,
        main_directories=base.main_directories,
        commands=base.commands,
        structure_notes=base.structure_notes,
        verification_guidance=base.verification_guidance,
        constraints=base.constraints,
        package_managers=base.package_managers,
        config_files=base.config_files,
        env_files=base.env_files,
        entry_points=base.entry_points,
        test_locations=base.test_locations,
        framework_notes=base.framework_notes,
        project_overview=llm.project_overview if _has_meaningful_markdown(llm.project_overview) else "",
        commands_raw=llm_commands,
        architecture_raw=llm.architecture if _has_meaningful_markdown(llm.architecture) else "",
        workflows_raw=llm.workflows if _has_meaningful_markdown(llm.workflows) else "",
    )


def _merge_command_blocks(llm_commands: str, base_commands: dict[str, str]) -> str:
    base_block = _render_fallback_commands(base_commands)
    if not _has_meaningful_markdown(llm_commands):
        return ""
    lines = [llm_commands.strip()]
    for key, label in (
        ("backend_test", "Backend tests"),
        ("frontend_build", "Frontend build"),
        ("backend_dev", "Backend dev server"),
        ("frontend_dev", "Frontend dev server"),
    ):
        command = base_commands.get(key)
        if command and not _command_already_present(llm_commands, command):
            lines.append(f"- {label}: `{command}`")
    if len(lines) == 1 and base_block and not _has_executable_command_hint(llm_commands):
        return base_block
    return "\n".join(lines)


def _command_already_present(text: str, command: str) -> bool:
    if command in text:
        return True
    tail = command.split("&&")[-1].strip()
    return bool(tail and tail in text)


def _has_executable_command_hint(text: str) -> bool:
    return any(
        re.search(r"\b(pytest|npm|pnpm|yarn|uvicorn|python|pip|make|docker|tox)\b", line)
        for line in text.splitlines()
    )


def _has_meaningful_markdown(text: str) -> bool:
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped in {"```", "```bash"}:
            continue
        return True
    return False


def _commands_from_package_json(root: Path) -> dict[str, str]:
    package_json = root / "package.json"
    try:
        data = json.loads(package_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    scripts = data.get("scripts")
    if not isinstance(scripts, dict):
        scripts = {}

    package_manager = _node_package_manager(root)

    commands: dict[str, str] = {}
    if scripts:
        commands["install"] = f"{package_manager} install"
    script_mapping = {
        "dev": "dev",
        "start": "start",
        "serve": "serve",
        "test": "test",
        "test:unit": "test:unit",
        "test:e2e": "test:e2e",
        "e2e": "test:e2e",
        "coverage": "coverage",
        "lint": "lint",
        "format": "format",
        "typecheck": "typecheck",
        "type-check": "typecheck",
        "check": "check",
        "build": "build",
    }
    for script_name, command_key in script_mapping.items():
        if script_name in scripts:
            commands.setdefault(command_key, f"{package_manager} {script_name}")
    return commands


def _merge_missing_commands(commands: dict[str, str], discovered: dict[str, str]) -> None:
    for key, command in discovered.items():
        commands.setdefault(key, command)


def _node_package_manager(root: Path) -> str:
    if (root / "pnpm-lock.yaml").is_file() or (root / "pnpm-workspace.yaml").is_file():
        return "pnpm"
    if (root / "yarn.lock").is_file():
        return "yarn"
    if (root / "bun.lockb").is_file() or (root / "bun.lock").is_file():
        return "bun"
    return "npm"


def _python_package_managers(root: Path) -> list[str]:
    managers: list[str] = []
    if (root / "uv.lock").is_file():
        managers.append("uv")
    if (root / "poetry.lock").is_file():
        managers.append("Poetry")
    if (root / "requirements.txt").is_file():
        managers.append("pip")
    return managers


def _commands_from_makefile(root: Path) -> dict[str, str]:
    makefile = root / "Makefile"
    try:
        text = makefile.read_text(encoding="utf-8")
    except OSError:
        return {}
    commands: dict[str, str] = {}
    targets = set(re.findall(r"^([A-Za-z0-9_.-]+):", text, flags=re.MULTILINE))
    mapping = {
        "install": "make install",
        "dev": "make dev",
        "start": "make start",
        "serve": "make serve",
        "test": "make test",
        "test:unit": "make test-unit",
        "test:e2e": "make test-e2e",
        "coverage": "make coverage",
        "build": "make build",
        "lint": "make lint",
        "format": "make format",
        "typecheck": "make typecheck",
        "check": "make check",
        "migrate": "make migrate",
        "seed": "make seed",
    }
    target_aliases = {"test:unit": ("test-unit", "test_unit"), "test:e2e": ("test-e2e", "test_e2e")}
    for key, command in mapping.items():
        aliases = target_aliases.get(key, (key,))
        if any(alias in targets for alias in aliases):
            commands[key] = command
    return commands


def _commands_from_pyproject(root: Path) -> dict[str, str]:
    pyproject = root / "pyproject.toml"
    try:
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}

    tool = data.get("tool") if isinstance(data, dict) else {}
    if not isinstance(tool, dict):
        tool = {}

    commands: dict[str, str] = {}
    if "pytest" in tool:
        commands.setdefault("test", "pytest")
    if "ruff" in tool:
        commands.setdefault("lint", "ruff check .")
        commands.setdefault("format", "ruff format .")
    if "mypy" in tool:
        commands.setdefault("typecheck", "mypy .")
    if "black" in tool:
        commands.setdefault("format", "black .")
    return commands


def _commands_from_python_files(root: Path) -> dict[str, str]:
    commands: dict[str, str] = {}
    if (root / "uv.lock").is_file():
        commands.setdefault("install", "uv sync")
    elif (root / "poetry.lock").is_file():
        commands.setdefault("install", "poetry install")
    elif (root / "requirements.txt").is_file():
        commands.setdefault("install", "pip install -r requirements.txt")
    if (root / "tox.ini").is_file():
        commands.setdefault("test", "tox")
    if (root / "pytest.ini").is_file() or (root / "tests").is_dir():
        commands.setdefault("test", "pytest")
    return commands


def _commands_from_subprojects(root: Path) -> dict[str, str]:
    commands: dict[str, str] = {}
    backend = root / "backend"
    if backend.is_dir():
        if (backend / "requirements.txt").is_file():
            commands.setdefault("backend_install", "cd backend && pip install -r requirements.txt")
        if (backend / "tests").is_dir() or (backend / "pytest.ini").is_file():
            commands.setdefault("backend_test", "cd backend && pytest")
        if (backend / "app" / "main.py").is_file():
            commands.setdefault("backend_dev", "cd backend && uvicorn app.main:app --reload --host 127.0.0.1 --port 8000")

    frontend = root / "frontend"
    if (frontend / "package.json").is_file():
        package_manager = _node_package_manager(frontend)
        commands.setdefault("frontend_install", f"cd frontend && {package_manager} install")
        scripts = _package_json_scripts(frontend)
        if "dev" in scripts:
            commands.setdefault("frontend_dev", f"cd frontend && {package_manager} run dev")
        if "build" in scripts:
            commands.setdefault("frontend_build", f"cd frontend && {package_manager} run build")
        if "test" in scripts:
            commands.setdefault("frontend_test", f"cd frontend && {package_manager} run test")
    return commands


def _package_json_scripts(root: Path) -> dict[str, object]:
    try:
        data = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    scripts = data.get("scripts")
    return scripts if isinstance(scripts, dict) else {}


def _commands_from_docker(root: Path) -> dict[str, str]:
    if any((root / name).is_file() for name in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml")):
        return {"docker": "docker compose up"}
    return {}


def _commands_from_readme(root: Path) -> dict[str, str]:
    readme = root / "README.md"
    try:
        text = readme.read_text(encoding="utf-8")
    except OSError:
        return {}

    commands: dict[str, str] = {}
    patterns = {
        "install": [r"(?mi)^\s*(npm|pnpm|yarn|pip|poetry|uv)\s+install\b.*$"],
        "dev": [r"(?mi)^\s*(npm|pnpm|yarn|bun)\s+dev\b.*$", r"(?mi)^\s*make\s+dev\b.*$"],
        "start": [r"(?mi)^\s*(npm|pnpm|yarn|bun)\s+start\b.*$", r"(?mi)^\s*make\s+start\b.*$"],
        "test": [r"(?mi)^\s*(npm|pnpm|yarn|bun)\s+test\b.*$", r"(?mi)^\s*pytest\b.*$", r"(?mi)^\s*make\s+test\b.*$"],
        "build": [r"(?mi)^\s*(npm|pnpm|yarn|bun)\s+build\b.*$", r"(?mi)^\s*make\s+build\b.*$"],
        "lint": [r"(?mi)^\s*(npm|pnpm|yarn|bun)\s+lint\b.*$", r"(?mi)^\s*ruff\s+check\b.*$", r"(?mi)^\s*make\s+lint\b.*$"],
        "format": [r"(?mi)^\s*(npm|pnpm|yarn|bun)\s+format\b.*$", r"(?mi)^\s*ruff\s+format\b.*$", r"(?mi)^\s*make\s+format\b.*$"],
        "typecheck": [r"(?mi)^\s*(npm|pnpm|yarn|bun)\s+typecheck\b.*$", r"(?mi)^\s*mypy\b.*$", r"(?mi)^\s*make\s+typecheck\b.*$"],
    }
    for key, regexes in patterns.items():
        for pattern in regexes:
            match = re.search(pattern, text)
            if match:
                commands[key] = match.group(0).strip()
                break
    return commands


def _structure_notes_for_directories(main_directories: list[str]) -> list[str]:
    notes: list[str] = []
    mapping = {
        "src": "`src/` contains the primary application source code.",
        "tests": "`tests/` contains automated test coverage.",
        "test": "`test/` contains automated test coverage.",
        "apps": "`apps/` usually contains top-level deployable applications.",
        "packages": "`packages/` usually contains shared libraries or workspace packages.",
        "services": "`services/` usually contains backend or worker services.",
        "frontend": "`frontend/` usually contains the web UI.",
        "backend": "`backend/` usually contains backend APIs or services.",
        "api": "`api/` usually contains API routes or service handlers.",
        "app": "`app/` contains application code or framework routes.",
    }
    for name in main_directories:
        if name in mapping:
            notes.append(f"- {mapping[name]}")
    return notes


def _structure_notes_from_discovery(
    config_files: list[str],
    env_files: list[str],
    entry_points: list[str],
    test_locations: list[str],
    framework_notes: list[str],
) -> list[str]:
    notes: list[str] = []
    if entry_points:
        notes.append(f"- Likely entry points: {_join_paths(entry_points[:8])}.")
    if test_locations:
        notes.append(f"- Test locations detected: {_join_paths(test_locations[:8])}.")
    if config_files:
        notes.append(f"- Configuration files detected: {_join_paths(config_files[:12])}.")
    if env_files:
        notes.append(f"- Environment examples detected: {_join_paths(env_files[:6])}.")
    notes.extend(framework_notes)
    return notes


def _discover_config_files(root: Path) -> list[str]:
    names = (
        "README.md",
        "CONTRIBUTING.md",
        "package.json",
        "pnpm-workspace.yaml",
        "pyproject.toml",
        "requirements.txt",
        "setup.cfg",
        "tox.ini",
        "pytest.ini",
        "Makefile",
        "docker-compose.yml",
        "docker-compose.yaml",
        "compose.yml",
        "compose.yaml",
        "tsconfig.json",
        "ruff.toml",
        ".pre-commit-config.yaml",
    )
    files = [name for name in names if (root / name).is_file()]
    for pattern in ("vite.config.*", "next.config.*", "nuxt.config.*"):
        files.extend(_relative_files(root, pattern, limit=4))
    return _dedupe(files)


def _discover_env_files(root: Path) -> list[str]:
    names = (".env.example", ".env.sample", ".env.local.example", "env.example")
    return [name for name in names if (root / name).is_file()]


def _discover_entry_points(root: Path) -> list[str]:
    patterns = (
        "src/**/main.py",
        "src/**/app.py",
        "src/**/__main__.py",
        "backend/**/main.py",
        "backend/**/app.py",
        "api/**/main.py",
        "frontend/src/main.*",
        "frontend/src/App.*",
        "app/**/page.*",
        "app/**/layout.*",
        "pages/**/*.*",
        "main.py",
        "app.py",
    )
    files: list[str] = []
    for pattern in patterns:
        files.extend(_relative_files(root, pattern, limit=8))
    return _dedupe(files)[:20]


def _discover_test_locations(root: Path) -> list[str]:
    locations: list[str] = []
    for name in ("tests", "test", "frontend/tests", "backend/tests", "src/tests"):
        if (root / name).is_dir():
            locations.append(f"{name}/")
    for pattern in ("**/*test*.py", "**/*.test.*", "**/*.spec.*"):
        locations.extend(_relative_files(root, pattern, limit=8))
    return _dedupe(locations)[:20]


def _relative_files(root: Path, pattern: str, *, limit: int) -> list[str]:
    results: list[str] = []
    for path in root.glob(pattern):
        if len(results) >= limit:
            break
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if _is_ignored_relative_path(rel):
            continue
        results.append(rel)
    return results


def _is_ignored_relative_path(rel: str) -> bool:
    return any(part in _IGNORED_SCAN_DIRS for part in rel.split("/"))


def _detect_framework_notes(root: Path, config_files: list[str], entry_points: list[str]) -> list[str]:
    notes: list[str] = []
    package_json = root / "package.json"
    if package_json.is_file():
        try:
            data = json.loads(package_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
        deps: dict[str, object] = {}
        if isinstance(data, dict):
            for key in ("dependencies", "devDependencies"):
                value = data.get(key)
                if isinstance(value, dict):
                    deps.update(value)
        if "next" in deps or any(path.startswith("next.config.") for path in config_files):
            notes.append("- Next.js appears to be used based on `package.json` or `next.config.*`.")
        if "vite" in deps or any(path.startswith("vite.config.") for path in config_files):
            notes.append("- Vite appears to be used based on `package.json` or `vite.config.*`.")
        if "react" in deps:
            notes.append("- React appears to be used based on `package.json` dependencies.")
        if "vue" in deps:
            notes.append("- Vue appears to be used based on `package.json` dependencies.")
    for rel in entry_points[:10]:
        path = root / rel
        text = _read_small_text(path)
        if not text:
            continue
        if "fastapi" in text.lower():
            notes.append(f"- FastAPI appears to be used based on `{rel}`.")
        if "flask" in text.lower():
            notes.append(f"- Flask appears to be used based on `{rel}`.")
        if "django" in text.lower():
            notes.append(f"- Django appears to be used based on `{rel}`.")
    return _dedupe(notes)


def _read_small_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")[:20000]
    except OSError:
        return ""


def _structure_notes_from_readme(readme: Path) -> list[str]:
    try:
        text = readme.read_text(encoding="utf-8")
    except OSError:
        return []
    notes: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("- `") and " - " in stripped:
            left, right = stripped.split(" - ", 1)
            notes.append(f"- {left[2:-1]}: {right.strip()}")
            if len(notes) >= 4:
                break
    return notes


def _detect_constraints(root: Path, main_directories: list[str]) -> list[str]:
    constraints: list[str] = []
    for name in ("generated", "dist", "build", "coverage"):
        if (root / name).exists():
            constraints.append(f"- Treat `{name}/` as generated or derived output unless the task explicitly requires editing it.")
    if (root / "migrations").is_dir() or (root / "alembic").is_dir():
        constraints.append("- Treat migration history as append-only unless the task explicitly requires editing existing migrations.")
    if "packages" in main_directories or "apps" in main_directories:
        constraints.append("- Keep changes scoped to the relevant package or app instead of editing unrelated workspace modules.")
    return constraints


def _build_verification_guidance(
    commands: dict[str, str],
    main_directories: list[str],
    constraints: list[str],
    test_locations: list[str],
) -> list[str]:
    guidance: list[str] = []
    if "test" in commands:
        guidance.append(f"- Run `{commands['test']}` after behavior changes when it covers the affected area.")
    if "typecheck" in commands:
        guidance.append(f"- Run `{commands['typecheck']}` after typed API, model, or frontend contract changes.")
    if "lint" in commands:
        guidance.append(f"- Run `{commands['lint']}` before finishing when you touch code style-sensitive files.")
    if "format" in commands:
        guidance.append(f"- Use `{commands['format']}` when formatting drift is expected in touched files.")
    if "build" in commands:
        guidance.append(f"- Run `{commands['build']}` before finishing when your change affects packaging, bundling, or production output.")
    if test_locations:
        guidance.append(f"- Prefer focused tests from {_join_paths(test_locations[:4])} before broader verification.")
    if "frontend" in main_directories and "test" in commands:
        guidance.append("- For UI-only changes, prefer the frontend-focused checks first, then fall back to broader repo verification if needed.")
    if "backend" in main_directories or "services" in main_directories:
        guidance.append("- For backend or API changes, update or run the relevant service tests before broad end-to-end verification.")
    if not guidance:
        guidance.append("- Add the most relevant verification command for this repository once the preferred workflow is clear.")
    if constraints:
        guidance.append("- Re-check any generated or migration-related outputs only when your change directly affects them.")
    return guidance


def _join_paths(paths: list[str]) -> str:
    return ", ".join(f"`{path}`" for path in paths)


def _dedupe(lines: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for line in lines:
        if line in seen:
            continue
        seen.add(line)
        out.append(line)
    return out


def render_agents_markdown(facts: ProjectFacts) -> str:
    overview_block = facts.project_overview.strip() or _render_fallback_overview(facts)
    commands_block = facts.commands_raw.strip() or _render_fallback_commands(facts.commands)
    architecture_block = facts.architecture_raw.strip() or _render_fallback_architecture(facts)
    workflows_block = facts.workflows_raw.strip() or _render_fallback_workflows(facts)

    return "\n".join(
        [
            "# AGENTS.md",
            "",
            "## Project Overview",
            "<!-- AUTO:START overview -->",
            overview_block,
            "<!-- AUTO:END overview -->",
            "",
            "## Commands",
            "<!-- AUTO:START commands -->",
            commands_block,
            "<!-- AUTO:END commands -->",
            "",
            "## Architecture",
            "<!-- AUTO:START architecture -->",
            architecture_block,
            "<!-- AUTO:END architecture -->",
            "",
            "## Workflows",
            "<!-- AUTO:START workflows -->",
            workflows_block,
            "<!-- AUTO:END workflows -->",
            "",
            "## Manual Notes",
            "<!-- MANUAL -->",
            "<!-- Add durable human-written project rules here. /init will not overwrite this section. -->",
            "",
        ]
    )


def has_auto_agents_markers(text: str) -> bool:
    required = ("overview", "commands", "architecture", "workflows")
    return all(f"<!-- AUTO:START {name} -->" in text for name in required)


def _render_fallback_overview(facts: ProjectFacts) -> str:
    lines = [f"- Project type: {facts.project_type}"]
    if facts.primary_stack:
        lines.append(f"- Primary stack: {', '.join(facts.primary_stack)}")
    if facts.package_managers:
        lines.append(f"- Package managers/tools: {', '.join(facts.package_managers)}")
    if facts.main_directories:
        joined = ", ".join(f"`{name}/`" for name in facts.main_directories)
        lines.append(f"- Main directories: {joined}")
    if facts.entry_points:
        lines.append(f"- Likely entry points: {_join_paths(facts.entry_points[:6])}")
    if facts.config_files:
        lines.append(f"- Key config files: {_join_paths(facts.config_files[:8])}")
    return "\n".join(lines)


def _render_fallback_commands(commands: dict[str, str]) -> str:
    labels = {
        "install": "Install",
        "backend_install": "Backend install",
        "frontend_install": "Frontend install",
        "dev": "Dev",
        "backend_dev": "Backend dev server",
        "frontend_dev": "Frontend dev server",
        "start": "Start",
        "serve": "Serve",
        "test": "Test",
        "backend_test": "Backend tests",
        "frontend_test": "Frontend tests",
        "test:unit": "Unit tests",
        "test:e2e": "E2E tests",
        "coverage": "Coverage",
        "lint": "Lint",
        "format": "Format",
        "typecheck": "Typecheck",
        "check": "Check",
        "build": "Build",
        "frontend_build": "Frontend build",
        "docker": "Docker/dev services",
        "migrate": "Migrate",
        "seed": "Seed data",
    }
    lines: list[str] = []
    for key in _COMMAND_ORDER:
        if key in commands:
            if key == "install" and "backend_install" in commands and commands[key] == "pip install -r requirements.txt":
                continue
            if key == "test" and "backend_test" in commands and commands[key] == "pytest":
                continue
            lines.append(f"- {labels[key]}: `{commands[key]}`")
    if not lines:
        lines.append("- Add the repository's install, dev, test, lint, and build commands when they are known.")
    return "\n".join(lines)


def _render_fallback_architecture(facts: ProjectFacts) -> str:
    lines = list(facts.structure_notes)
    if not lines:
        lines.append("- Add the key repository directories and their responsibilities when they are known.")
    return "\n".join(lines)


def _render_fallback_workflows(facts: ProjectFacts) -> str:
    return "\n".join(_dedupe(facts.verification_guidance + facts.constraints))


def _extract_auto_block(text: str, name: str) -> str:
    start_marker = f"<!-- AUTO:START {name} -->"
    end_marker = f"<!-- AUTO:END {name} -->"
    start = text.index(start_marker)
    end = text.index(end_marker) + len(end_marker)
    return text[start:end]


def _replace_auto_block(text: str, name: str, replacement: str) -> str:
    start_marker = f"<!-- AUTO:START {name} -->"
    end_marker = f"<!-- AUTO:END {name} -->"
    start = text.index(start_marker)
    end = text.index(end_marker) + len(end_marker)
    return text[:start] + replacement + text[end:]
