from __future__ import annotations

import logging
from dataclasses import dataclass
import re
from typing import Any

from mybot.app.config import Settings
from mybot.llm.adapter import LLMClient
from mybot.runtime.subagent import SubagentManager

log = logging.getLogger(__name__)

_ANALYSIS_TOOL_NAMES = frozenset({"glob", "grep", "read_file"})


@dataclass(frozen=True)
class LLMAnalysisResult:
    project_overview: str = ""
    commands: str = ""
    architecture: str = ""
    workflows: str = ""
    status: str = "skipped"
    reason: str = ""


def analyze_codebase_safe(
    *,
    settings: Settings,
    client: LLMClient | None,
    tool_handlers: dict[str, Any] | None,
    tools: list[dict[str, Any]] | None,
) -> LLMAnalysisResult:
    if client is None:
        return LLMAnalysisResult(status="skipped", reason="missing_client")
    if not tool_handlers:
        return LLMAnalysisResult(status="skipped", reason="missing_tool_handlers")
    if not tools:
        return LLMAnalysisResult(status="skipped", reason="missing_tools")
    child_tools, child_handlers = _analysis_tool_subset(tools, tool_handlers)
    if not child_tools or not child_handlers:
        return LLMAnalysisResult(status="skipped", reason="missing_analysis_tools")
    try:
        return analyze_codebase(
            settings=settings,
            client=client,
            tool_handlers=child_handlers,
            tools=child_tools,
        )
    except Exception as exc:
        log.warning("AGENTS analyzer failed, falling back to deterministic scan: %s", exc, exc_info=True)
        return LLMAnalysisResult(status="failed", reason=str(exc)[:200])


def analyze_codebase(
    *,
    settings: Settings,
    client: LLMClient,
    tool_handlers: dict[str, Any],
    tools: list[dict[str, Any]],
) -> LLMAnalysisResult:
    child_tools, child_handlers = _analysis_tool_subset(tools, tool_handlers)
    if not child_tools or not child_handlers:
        return LLMAnalysisResult(status="skipped", reason="missing_analysis_tools")
    subagent = SubagentManager(
        settings=settings,
        client=client,
        child_tools=child_tools,
        child_handlers=child_handlers,
        max_tool_rounds=16,
    )
    summary = subagent.run(_analysis_prompt())
    result = parse_analysis_response(summary)
    has_content = any((result.project_overview, result.commands, result.architecture, result.workflows))
    if not has_content:
        return LLMAnalysisResult(status="empty", reason=_unsupported_sections_reason(summary))
    return LLMAnalysisResult(
        project_overview=result.project_overview,
        commands=result.commands,
        architecture=result.architecture,
        workflows=result.workflows,
        status="completed",
    )


def _analysis_prompt() -> str:
    return """Analyze this repository and return complete, project-specific AGENTS.md section content for future coding-agent sessions.

You are analysis-only. Do not create, edit, overwrite, or refresh AGENTS.md or any other file. The parent process will render and write AGENTS.md after parsing your final answer.

Use tools proactively:
- First use glob to discover the repo structure, config files, source roots, test roots, and likely entry points.
- Use read_file on README.md, CONTRIBUTING.md, package.json, pyproject.toml, requirements.txt, Makefile, docker-compose files, env examples, existing AGENTS.md/CLAUDE.md, .cursorrules, .windsurfrules, and likely entry points you discover.
- Use grep to identify frameworks, API routes, entry points, test patterns, environment variables, response conventions, naming patterns, generated files, and operational gotchas.
- Do not inspect dependency directories, build outputs, caches, binary assets, or generated output unless they are directly relevant: node_modules, .venv, venv, .git, dist, build, coverage, .next, .nuxt, __pycache__, .pytest_cache.
- Use no more than 12 tool calls total. After that, stop using tools and return the final four sections from the evidence already gathered.

Target 80-180 lines for non-trivial repositories. Prefer useful project-specific detail over brevity.

Only include durable, project-specific facts that would change how an agent works:
- build, test, lint, typecheck, dev, and eval commands, including where they must be run
- architecture and repository structure that are not obvious from filenames alone
- important entry points for common change types
- coding conventions visible in the repository
- common workflows and focused verification steps
- setup quirks, operational gotchas, generated files, and paths that need special care
- references to existing instruction sources when they matter

Do not include generic advice like "write clean code" or "run tests" unless tied to this repo's actual commands.
Do not include low-confidence guesses. If a critical setup detail cannot be inferred from files, omit it.
Do not include absent-file inventory such as "no AGENTS.md", "no CI config", or "no .cursorrules"; missing files are not durable project guidance.
Do not include future plans, roadmap items, or planned migrations unless they are explicitly documented in inspected files; if included, cite the file or wording that supports them.
Do not copy secret, token, password, credential, API key, or private key literal values into AGENTS.md. Describe their location/purpose instead, e.g. "hardcoded development JWT secret in `auth.py`" or "hardcoded development employee credentials".

Return ONLY the final content in this EXACT structure. Do not say you created a file, do not summarize your process, and do not add "Key facts extracted" or any preamble/postscript. Keep each item concise, factual, and tied to inspected files where possible.
You must provide a final text answer with all four section headings even if some details are sparse. Never end with only tool calls.

Section boundaries are strict:
- PROJECT_OVERVIEW is only a short product/stack summary. Do not put entry-point lists, file inventories, API conventions, operational notes, test guidance, or workflow gotchas there.
- COMMANDS must contain only executable setup/dev/test/build commands and their working directories. Do not put API conventions, auth flow, status flow, CORS, proxy, WebSocket, or operational notes there.
- Use fenced code blocks with a language tag for multi-line commands, preferably ```bash.
- ARCHITECTURE must contain directories, important files, entry points, data stores, API clients, routers, and major runtime components.
- WORKFLOWS must contain coding conventions, API response contracts, auth flow, verification guidance, lifecycle/status constraints, gotchas, and operational caveats.
- If you want subheadings, only use them under the correct section.

## PROJECT_OVERVIEW
<bullets or short paragraphs>

## COMMANDS
<bullets grouped by purpose, include working directories when relevant>

## ARCHITECTURE
<bullets grouped by directory or subsystem, include entry points for common changes>

## WORKFLOWS
<bullets covering conventions, verification, gotchas, and paths needing special care>

Only include information you can support from files you inspected. Do not guess."""


def _analysis_tool_subset(
    tools: list[dict[str, Any]],
    tool_handlers: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    child_tools = [tool for tool in tools if str(tool.get("name") or "") in _ANALYSIS_TOOL_NAMES]
    child_handlers = {name: handler for name, handler in tool_handlers.items() if name in _ANALYSIS_TOOL_NAMES}
    return child_tools, child_handlers


def parse_analysis_response(text: str) -> LLMAnalysisResult:
    if not text.strip():
        return LLMAnalysisResult(status="empty", reason="empty_response")

    sections = _split_sections(text)
    sections = _repair_key_fact_bullets(sections)
    sections = _filter_low_value_lines(sections)
    sections = _normalize_section_lines(sections)
    return LLMAnalysisResult(
        project_overview=_raw_block(sections.get("PROJECT_OVERVIEW", [])),
        commands=_raw_block(sections.get("COMMANDS", [])),
        architecture=_raw_block(sections.get("ARCHITECTURE", [])),
        workflows=_raw_block(sections.get("WORKFLOWS", [])),
    )


def _split_sections(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        heading = _markdown_heading(line)
        if heading is not None:
            level, heading_title = heading
            detected_heading = _canonical_section_name(heading_title)
            if detected_heading is not None:
                current = detected_heading
                sections.setdefault(current, [])
                continue
            if level <= 2:
                current = None
                continue
        detected = _section_from_bare_line(line)
        if detected is not None:
            current = detected
            sections.setdefault(current, [])
            continue
        if current is None:
            continue
        sections[current].append(line)
    return sections


def _repair_key_fact_bullets(sections: dict[str, list[str]]) -> dict[str, list[str]]:
    overview = sections.get("PROJECT_OVERVIEW", [])
    repaired = {name: list(lines) for name, lines in sections.items()}
    for name, lines in list(repaired.items()):
        repaired[name] = _strip_internal_label_bullets(lines, name)
    if not overview:
        return repaired

    repaired_overview: list[str] = []
    for line in overview:
        target, cleaned = _classify_key_fact_bullet(line)
        if target is None:
            repaired_overview.append(line)
            continue
        if target == "PROJECT_OVERVIEW":
            if cleaned:
                repaired_overview.append(cleaned)
            continue
        repaired.setdefault(target, [])
        if cleaned:
            repaired[target].append(cleaned)
    repaired["PROJECT_OVERVIEW"] = _strip_analysis_log_lines(repaired_overview)
    return repaired


def _strip_internal_label_bullets(lines: list[str], section: str) -> list[str]:
    stripped: list[str] = []
    for line in lines:
        target, cleaned = _classify_key_fact_bullet(line)
        if target == section and cleaned:
            stripped.append(cleaned)
        else:
            stripped.append(line)
    return stripped


def _classify_key_fact_bullet(line: str) -> tuple[str | None, str]:
    match = re.match(r"^(\s*[-*]\s+)(?:\*\*)?([^:*：()]+?)(?:\*\*)?(?:\s*\([^)]*\))?\s*[:：]\s*(.*)$", line)
    if not match:
        return None, line
    prefix, raw_key, value = match.groups()
    key = _normalize_title(raw_key)
    target = _target_for_key_fact(key)
    if target is None:
        return None, line
    cleaned = value.strip()
    if not cleaned:
        return target, ""
    if target == "PROJECT_OVERVIEW":
        return target, f"{prefix}{cleaned}"
    if target == "COMMANDS":
        if key in {"commands", "command", "命令", "常用命令", "开发命令"}:
            return target, f"{prefix}{cleaned}"
        return target, f"{prefix}{raw_key.strip()}: {cleaned}"
    return target, f"{prefix}{cleaned}"


def _target_for_key_fact(key: str) -> str | None:
    if key in {"project overview", "overview", "project summary", "summary", "项目概览", "概览"}:
        return "PROJECT_OVERVIEW"
    if "command" in key or key in {"命令", "常用命令", "开发命令"}:
        return "COMMANDS"
    if key in {"architecture", "structure", "架构", "项目架构", "项目结构", "仓库结构"}:
        return "ARCHITECTURE"
    if key in {"conventions", "gotchas", "workflows", "workflow", "约定", "注意事项", "工作流"}:
        return "WORKFLOWS"
    return None


def _strip_analysis_log_lines(lines: list[str]) -> list[str]:
    stripped: list[str] = []
    for line in lines:
        normalized = " ".join(line.strip().lower().split())
        if not normalized:
            stripped.append(line)
            continue
        if normalized.startswith("created `agents.md`") or normalized.startswith("created agents.md"):
            continue
        if normalized.startswith("created a comprehensive `agents.md`") or normalized.startswith("created a comprehensive agents.md"):
            continue
        if normalized.endswith("covering:") and "agents.md" in normalized:
            continue
        if normalized in {"key facts extracted:", "key facts extracted"}:
            continue
        stripped.append(line)
    return stripped


def _filter_low_value_lines(sections: dict[str, list[str]]) -> dict[str, list[str]]:
    filtered: dict[str, list[str]] = {}
    for name, lines in sections.items():
        out: list[str] = []
        for line in lines:
            if _is_low_value_analysis_line(line):
                continue
            if _is_empty_section_heading(line):
                continue
            if name == "COMMANDS" and _line_mentions_credentials(line):
                continue
            out.append(line)
        filtered[name] = out
    return filtered


def _is_low_value_analysis_line(line: str) -> bool:
    normalized = " ".join(line.strip().lower().split())
    if not normalized:
        return False
    if any(phrase in normalized for phrase in ("no existing agents.md", "no agents.md", "no claude.md")):
        return True
    if any(phrase in normalized for phrase in ("no .cursorrules", "no .windsurfrules", "no cursorrules", "no windsurfrules")):
        return True
    if "no ci" in normalized or "no existing ci" in normalized or "ci config found" in normalized:
        return True
    if "no lint" in normalized or "no linting" in normalized or "no formatting config" in normalized:
        return True
    if "not found" in normalized and any(term in normalized for term in ("agents.md", "claude.md", "cursorrules", "windsurfrules", "ci config")):
        return True
    if "were found" in normalized and any(term in normalized for term in (".eslintrc", "ruff.toml", "prettier", "linting", "formatting")):
        return True
    if "future" in normalized and any(term in normalized for term in ("plan", "migration", "mysql", "database integration")) and "readme" not in normalized:
        return True
    return False


def _is_empty_section_heading(line: str) -> bool:
    stripped = line.strip()
    if not stripped.startswith("###"):
        return False
    title = stripped.lstrip("#").strip()
    return _canonical_section_name(title) is not None or _normalize_title(title) in {"verification", "testing", "tests"}


def _normalize_section_lines(sections: dict[str, list[str]]) -> dict[str, list[str]]:
    return {
        name: _normalize_command_fences([_redact_sensitive_literals(line) for line in lines])
        for name, lines in sections.items()
    }


def _normalize_command_fences(lines: list[str]) -> list[str]:
    normalized: list[str] = []
    in_fence = False
    fence_start_index: int | None = None
    for line in lines:
        stripped = line.strip()
        fence = re.match(r"^```(\w+)?\s*$", stripped)
        if fence:
            if in_fence:
                normalized.append("```")
                in_fence = False
                fence_start_index = None
            else:
                in_fence = True
                fence_start_index = len(normalized)
                lang = fence.group(1) or _infer_fence_language(lines, len(normalized) + 1)
                normalized.append(f"```{lang}")
            continue
        normalized.append(line)
    if in_fence and fence_start_index is not None:
        has_content = any(line.strip() for line in normalized[fence_start_index + 1 :])
        if has_content:
            normalized.append("```")
        else:
            del normalized[fence_start_index:]
    return normalized


def _infer_fence_language(lines: list[str], content_start: int) -> str:
    sample = "\n".join(line.strip() for line in lines[content_start : content_start + 8])
    if "├──" in sample or "└──" in sample or "│" in sample:
        return "text"
    return "bash"


def _redact_sensitive_literals(line: str) -> str:
    if not _line_mentions_sensitive_key(line):
        return line
    line = re.sub(
        r"(`?)([A-Za-z0-9_]*(?:secret|token|password|api[_-]?key|private[_-]?key)[A-Za-z0-9_]*)(`?\s*[:=]\s*)(`?)([^`\s,;)]{6,})(`?)",
        lambda match: f"{match.group(1)}{match.group(2)}{match.group(3)}{match.group(4)}<redacted>{match.group(6)}",
        line,
        flags=re.IGNORECASE,
    )
    line = re.sub(
        r"((?:secret|token|password|api[_-]?key|private[_-]?key)\s+(?:is|value|literal)\s+)(`?)([^`\s,;)]{6,})(`?)",
        lambda match: f"{match.group(1)}{match.group(2)}<redacted>{match.group(4)}",
        line,
        flags=re.IGNORECASE,
    )
    line = re.sub(
        r"((?:secret|token|password|api[_-]?key|private[_-]?key)\s+value\s*[:=]\s*)(`?)([^`\s,;)]{6,})(`?)",
        lambda match: f"{match.group(1)}{match.group(2)}<redacted>{match.group(4)}",
        line,
        flags=re.IGNORECASE,
    )
    line = re.sub(
        r"(Secret\s*:\s*)(`?)([^`\s,;)]{6,})(`?)",
        lambda match: f"{match.group(1)}{match.group(2)}<redacted>{match.group(4)}",
        line,
    )
    line = re.sub(
        r"(?<!/)`?\b(admin|root|test|user)`?\s*/\s*`?([^`\s,;).]+)`?",
        lambda match: f"{match.group(1)} / <redacted>",
        line,
        flags=re.IGNORECASE,
    )
    if re.search(r"credential|employee list", line, flags=re.IGNORECASE):
        line = re.sub(
            r"`?\b(admin|root|test|user)`?\s*/\s*`?([^`\s,;).]+)`?",
            lambda match: f"{match.group(1)} / <redacted>",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"(?<!api/)`?\b(admin|root|test|user)\s*/\s*([^`\s,;)]+)`?",
            lambda match: f"{match.group(1)} / <redacted>",
            line,
            flags=re.IGNORECASE,
        )
    if "jwt secret" in line.lower() or "secret" in line.lower():
        line = re.sub(
            r"(JWT secret is\s+)(?:<redacted>\s+as\s+)?([`\"])([^`\"]{6,})([`\"])",
            r"\1<redacted>",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"(JWT secret is\s+)(?:<redacted>\s+as\s+)?[`\"]([^`\"]{6,})[`\"]",
            r"\1<redacted>",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"(secret\s+(?:in|is|as)\s+)([`\"])([^`\"]{6,})([`\"])",
            r"\1\2<redacted>\4",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(
            r"(?<!api/)`?\b(admin|root|test|user)\s*[:=]\s*([^`\s,;)]+)`?",
            lambda match: f"{match.group(1)}:<redacted>",
            line,
            flags=re.IGNORECASE,
        )
    line = re.sub(r"\s+line\s+\d+", "", line, flags=re.IGNORECASE)
    return line


def _line_mentions_sensitive_key(line: str) -> bool:
    return re.search(r"secret|token|password|credential|employee list|api[_-]?key|private[_-]?key", line, flags=re.IGNORECASE) is not None or re.search(
        r"`?\b(admin|root|test|user)`?\s*/\s*`?[^`\s,;).]+`?",
        line,
        flags=re.IGNORECASE,
    ) is not None


def _line_mentions_credentials(line: str) -> bool:
    return re.search(r"credential|username|password|employee list", line, flags=re.IGNORECASE) is not None


def _markdown_heading(line: str) -> tuple[int, str] | None:
    stripped = line.strip()
    heading = re.match(r"^(#{1,6})\s+(.+?)\s*$", stripped)
    if heading:
        return len(heading.group(1)), heading.group(2)
    return None


def _section_from_bare_line(line: str) -> str | None:
    stripped = line.strip()
    if not stripped:
        return None
    bare = re.match(r"^([A-Za-z_][A-Za-z0-9_ /&:-]{2,80}|[\u4e00-\u9fff][\u4e00-\u9fff /&:-]{1,40})\s*$", stripped)
    if bare:
        return _canonical_section_name(bare.group(1))
    return None


def _canonical_section_name(title: str) -> str | None:
    normalized = _normalize_title(title)
    normalized = " ".join(normalized.split())
    mapping = {
        "project overview": "PROJECT_OVERVIEW",
        "overview": "PROJECT_OVERVIEW",
        "repository overview": "PROJECT_OVERVIEW",
        "project summary": "PROJECT_OVERVIEW",
        "summary": "PROJECT_OVERVIEW",
        "项目概览": "PROJECT_OVERVIEW",
        "项目概要": "PROJECT_OVERVIEW",
        "项目总结": "PROJECT_OVERVIEW",
        "概览": "PROJECT_OVERVIEW",
        "commands": "COMMANDS",
        "command": "COMMANDS",
        "development commands": "COMMANDS",
        "dev commands": "COMMANDS",
        "commands and verification": "COMMANDS",
        "commands verification": "COMMANDS",
        "scripts": "COMMANDS",
        "命令": "COMMANDS",
        "常用命令": "COMMANDS",
        "开发命令": "COMMANDS",
        "architecture": "ARCHITECTURE",
        "key architecture": "ARCHITECTURE",
        "repository structure": "ARCHITECTURE",
        "project structure": "ARCHITECTURE",
        "architecture and structure": "ARCHITECTURE",
        "architecture structure": "ARCHITECTURE",
        "structure": "ARCHITECTURE",
        "entry points": "ARCHITECTURE",
        "entry points files": "ARCHITECTURE",
        "entry points and files": "ARCHITECTURE",
        "entrypoints files": "ARCHITECTURE",
        "架构": "ARCHITECTURE",
        "项目架构": "ARCHITECTURE",
        "仓库结构": "ARCHITECTURE",
        "项目结构": "ARCHITECTURE",
        "workflows": "WORKFLOWS",
        "workflow": "WORKFLOWS",
        "development workflow": "WORKFLOWS",
        "conventions": "WORKFLOWS",
        "workflow expectations": "WORKFLOWS",
        "workflows and gotchas": "WORKFLOWS",
        "workflows gotchas": "WORKFLOWS",
        "verification and gotchas": "WORKFLOWS",
        "gotchas": "WORKFLOWS",
        "api conventions": "WORKFLOWS",
        "api convention": "WORKFLOWS",
        "operational notes": "WORKFLOWS",
        "operation notes": "WORKFLOWS",
        "工作流": "WORKFLOWS",
        "开发流程": "WORKFLOWS",
        "约定": "WORKFLOWS",
        "注意事项": "WORKFLOWS",
    }
    return mapping.get(normalized)


def _normalize_title(title: str) -> str:
    normalized = title.strip()
    normalized = normalized.strip("#*`[](){}：: ")
    normalized = re.sub(r"^\s*\d+[.)]\s*", "", normalized)
    normalized = normalized.strip("#*`[](){}：: ")
    normalized = re.sub(r"\s*/\s*", " ", normalized)
    normalized = re.sub(r"\s*&\s*", " and ", normalized)
    normalized = normalized.lower().replace("_", " ").replace("-", " ")
    normalized = normalized.rstrip("：:")
    return normalized.strip()


def _unsupported_sections_reason(text: str) -> str:
    headings = _detected_headings(text)
    if headings:
        joined = ", ".join(f'"{heading}"' for heading in headings[:6])
        suffix = "..." if len(headings) > 6 else ""
        return f"no_supported_sections; detected headings: {joined}{suffix}"
    preview = " ".join(text.strip().split())[:160]
    if preview:
        return f'no_supported_sections; response started with: "{preview}"'
    return "no_supported_sections"


def _detected_headings(text: str) -> list[str]:
    headings: list[str] = []
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        match = re.match(r"^#{1,6}\s+(.+?)\s*$", stripped)
        if match:
            headings.append(match.group(1).strip())
            continue
        if len(headings) < 6 and _looks_like_bare_heading(stripped):
            headings.append(stripped)
    return _dedupe(headings)


def _looks_like_bare_heading(line: str) -> bool:
    if len(line) > 80 or line.startswith(("- ", "* ", "```")):
        return False
    return _canonical_section_name(line) is not None or line.endswith((":", "："))


def _raw_block(lines: list[str]) -> str:
    while lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return "\n".join(lines)


def _dedupe(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        out.append(value)
    return out
