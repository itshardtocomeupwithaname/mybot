from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
import re
import tomllib

from mybot.app.agents_analyzer import LLMAnalysisResult, analyze_codebase_safe
from mybot.app.config import Settings
from mybot.llm.adapter import LLMClient


@dataclass(frozen=True)
class ProjectFacts:
    project_type: str
    primary_stack: list[str]
    main_directories: list[str]
    commands: dict[str, str]
    structure_notes: list[str]
    verification_guidance: list[str]
    constraints: list[str]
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


@dataclass(frozen=True)
class AgentsRefreshResult:
    updated: bool
    path: Path
    content: str
    reason: str


@dataclass(frozen=True)
class AgentsUpsertResult:
    action: str
    path: Path
    content: str
    reason: str


def upsert_agents_file(workdir: Path) -> AgentsUpsertResult:
    return upsert_agents_file_with_analysis(workdir)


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
        return AgentsUpsertResult(action="created", path=result.path, content=result.content, reason=result.reason)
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
    return AgentsUpsertResult(action=action, path=result.path, content=result.content, reason=result.reason)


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
    return AgentsInitResult(created=True, path=path, content=content, reason="created")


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
    updated = _replace_auto_block(current, "overview", overview_block)
    updated = _replace_auto_block(updated, "commands", commands_block)
    updated = _replace_auto_block(updated, "architecture", architecture_block)
    updated = _replace_auto_block(updated, "workflows", workflows_block)
    path.write_text(updated, encoding="utf-8")
    return AgentsRefreshResult(updated=True, path=path, content=updated, reason="refreshed")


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
    if package_json.is_file() and "Node.js" not in primary_stack:
        primary_stack.append("Node.js")
        commands.update(_commands_from_package_json(root))
    if pnpm_workspace.is_file() and "pnpm" not in primary_stack:
        primary_stack.append("pnpm")

    commands.update(_commands_from_makefile(root))
    commands.update(_commands_from_pyproject(root))
    commands.update(_commands_from_readme(root))

    if pyproject.is_file() and (root / "tests").is_dir() and "test" not in commands:
        commands["test"] = "pytest"

    main_directories = [
        entry
        for entry in ("src", "tests", "apps", "packages", "services", "frontend", "backend")
        if (root / entry).is_dir()
    ]

    structure_notes.extend(_structure_notes_for_directories(main_directories))
    if readme.is_file():
        structure_notes.extend(_structure_notes_from_readme(readme))

    constraints.extend(_detect_constraints(root, main_directories))
    verification_guidance.extend(_build_verification_guidance(commands, main_directories, constraints))

    return ProjectFacts(
        project_type=project_type,
        primary_stack=primary_stack,
        main_directories=main_directories,
        commands=commands,
        structure_notes=_dedupe(structure_notes),
        verification_guidance=_dedupe(verification_guidance),
        constraints=_dedupe(constraints),
    )


def merge_facts(base: ProjectFacts, llm: LLMAnalysisResult) -> ProjectFacts:
    return ProjectFacts(
        project_type=base.project_type,
        primary_stack=base.primary_stack,
        main_directories=base.main_directories,
        commands=base.commands,
        structure_notes=base.structure_notes,
        verification_guidance=base.verification_guidance,
        constraints=base.constraints,
        project_overview=llm.project_overview,
        commands_raw=llm.commands,
        architecture_raw=llm.architecture,
        workflows_raw=llm.workflows,
    )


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

    package_manager = "npm"
    if (root / "pnpm-lock.yaml").is_file() or (root / "pnpm-workspace.yaml").is_file():
        package_manager = "pnpm"
    elif (root / "yarn.lock").is_file():
        package_manager = "yarn"

    commands: dict[str, str] = {}
    if scripts:
        commands["install"] = f"{package_manager} install"
    for key in ("test", "build", "lint", "dev"):
        if key in scripts:
            commands[key] = f"{package_manager} {key}"
    return commands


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
        "test": "make test",
        "build": "make build",
        "lint": "make lint",
        "dev": "make dev",
    }
    for key, command in mapping.items():
        if key in targets:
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
    return commands


def _commands_from_readme(root: Path) -> dict[str, str]:
    readme = root / "README.md"
    try:
        text = readme.read_text(encoding="utf-8")
    except OSError:
        return {}

    commands: dict[str, str] = {}
    patterns = {
        "install": [r"(?mi)^\s*(npm|pnpm|yarn|pip|poetry|uv)\s+install\b.*$"],
        "test": [r"(?mi)^\s*(npm|pnpm|yarn)\s+test\b.*$", r"(?mi)^\s*pytest\b.*$", r"(?mi)^\s*make\s+test\b.*$"],
        "build": [r"(?mi)^\s*(npm|pnpm|yarn)\s+build\b.*$", r"(?mi)^\s*make\s+build\b.*$"],
        "lint": [r"(?mi)^\s*(npm|pnpm|yarn)\s+lint\b.*$", r"(?mi)^\s*ruff\s+check\b.*$", r"(?mi)^\s*make\s+lint\b.*$"],
        "dev": [r"(?mi)^\s*(npm|pnpm|yarn)\s+dev\b.*$", r"(?mi)^\s*make\s+dev\b.*$"]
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
        "apps": "`apps/` usually contains top-level deployable applications.",
        "packages": "`packages/` usually contains shared libraries or workspace packages.",
        "services": "`services/` usually contains backend or worker services.",
        "frontend": "`frontend/` usually contains the web UI.",
        "backend": "`backend/` usually contains backend APIs or services.",
    }
    for name in main_directories:
        if name in mapping:
            notes.append(f"- {mapping[name]}")
    return notes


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


def _build_verification_guidance(commands: dict[str, str], main_directories: list[str], constraints: list[str]) -> list[str]:
    guidance: list[str] = []
    if "test" in commands:
        guidance.append(f"- Run `{commands['test']}` after behavior changes when it covers the affected area.")
    if "lint" in commands:
        guidance.append(f"- Run `{commands['lint']}` before finishing when you touch code style-sensitive files.")
    if "build" in commands:
        guidance.append(f"- Run `{commands['build']}` before finishing when your change affects packaging, bundling, or production output.")
    if "frontend" in main_directories and "test" in commands:
        guidance.append("- For UI-only changes, prefer the frontend-focused checks first, then fall back to broader repo verification if needed.")
    if "backend" in main_directories or "services" in main_directories:
        guidance.append("- For backend or API changes, update or run the relevant service tests before broad end-to-end verification.")
    if not guidance:
        guidance.append("- Add the most relevant verification command for this repository once the preferred workflow is clear.")
    if constraints:
        guidance.append("- Re-check any generated or migration-related outputs only when your change directly affects them.")
    return guidance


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
    if facts.main_directories:
        joined = ", ".join(f"`{name}/`" for name in facts.main_directories)
        lines.append(f"- Main directories: {joined}")
    return "\n".join(lines)


def _render_fallback_commands(commands: dict[str, str]) -> str:
    labels = {
        "install": "Install",
        "test": "Test",
        "build": "Build",
        "lint": "Lint",
        "dev": "Dev",
    }
    lines: list[str] = []
    for key in ("install", "test", "build", "lint", "dev"):
        if key in commands:
            lines.append(f"- {labels[key]}: `{commands[key]}`")
    if not lines:
        lines.append("- Add the repository's install, dev, test, lint, and build commands when they are known.")
    return "\n".join(lines)


def _render_fallback_architecture(facts: ProjectFacts) -> str:
    lines = facts.structure_notes or ["- Add the key repository directories and their responsibilities when they are known."]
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
