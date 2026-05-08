from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from mybot.app.config import Settings
from mybot.llm.adapter import LLMClient
from mybot.runtime.subagent import SubagentManager

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class LLMAnalysisResult:
    project_summary: str = ""
    commands_raw: str = ""
    architecture_raw: str = ""
    domain_concepts: list[str] = field(default_factory=list)
    api_conventions: list[str] = field(default_factory=list)
    testing_patterns: list[str] = field(default_factory=list)
    conventions: list[str] = field(default_factory=list)
    gotchas: list[str] = field(default_factory=list)
    verification_guidance: list[str] = field(default_factory=list)


def analyze_codebase_safe(
    *,
    settings: Settings,
    client: LLMClient | None,
    tool_handlers: dict[str, Any] | None,
    tools: list[dict[str, Any]] | None,
) -> LLMAnalysisResult:
    if client is None or not tool_handlers or not tools:
        return LLMAnalysisResult()
    try:
        return analyze_codebase(
            settings=settings,
            client=client,
            tool_handlers=tool_handlers,
            tools=tools,
        )
    except Exception as exc:
        log.warning("AGENTS analyzer failed, falling back to deterministic scan: %s", exc, exc_info=True)
        return LLMAnalysisResult()


def analyze_codebase(
    *,
    settings: Settings,
    client: LLMClient,
    tool_handlers: dict[str, Any],
    tools: list[dict[str, Any]],
) -> LLMAnalysisResult:
    child_tools = [
        tool
        for tool in tools
        if tool.get("name") not in {"compact", "run_subagent"}
    ]
    child_handlers = {
        name: handler
        for name, handler in tool_handlers.items()
        if name not in {"compact", "run_subagent"}
    }
    subagent = SubagentManager(
        settings=settings,
        client=client,
        child_tools=child_tools,
        child_handlers=child_handlers,
    )
    summary = subagent.run(_analysis_prompt())
    return parse_analysis_response(summary)


def _analysis_prompt() -> str:
    return """Analyze this codebase to create a project-specific AGENTS.md file.

Use tools proactively:
- Use glob to discover the repo structure, config files, and source files.
- Use read_file on README.md, package.json, pyproject.toml, requirements.txt, Makefile, docker-compose files, and all likely entry points you discover.
- Use grep to identify frameworks, API patterns, auth patterns, test patterns, response conventions, and naming patterns.
- Use bash only when it helps confirm real commands or structure.

Focus on facts future agent sessions actually need:
- what the project is and any key technical decisions
- what commands should be run for each subsystem
- how the architecture is organized at the file/module level
- what domain concepts are important but not obvious from filenames
- what API conventions, testing patterns, gotchas, and verification steps matter

Return your final answer in this EXACT structure. Keep each item concise and factual.

## PROJECT_SUMMARY
<2-3 sentences>

## COMMANDS
<grouped by subsystem, keep markdown formatting>

## ARCHITECTURE
<grouped by subsystem or directory, describe key files and architectural decisions>

## DOMAIN_CONCEPTS
<one bullet per line>

## API_CONVENTIONS
<one bullet per line>

## TESTING_PATTERNS
<one bullet per line>

## CONVENTIONS
<one bullet per line>

## GOTCHAS
<one bullet per line>

## VERIFICATION_GUIDANCE
<one bullet per line>

Only include information you can support from files you inspected. Do not guess."""


def parse_analysis_response(text: str) -> LLMAnalysisResult:
    if not text.strip():
        return LLMAnalysisResult()

    sections = _split_sections(text)
    return LLMAnalysisResult(
        project_summary=_single_line(sections.get("PROJECT_SUMMARY", [])),
        commands_raw=_raw_block(sections.get("COMMANDS", [])),
        architecture_raw=_raw_block(sections.get("ARCHITECTURE", [])),
        domain_concepts=_bullet_list(sections.get("DOMAIN_CONCEPTS", [])),
        api_conventions=_bullet_list(sections.get("API_CONVENTIONS", [])),
        testing_patterns=_bullet_list(sections.get("TESTING_PATTERNS", [])),
        conventions=_bullet_list(sections.get("CONVENTIONS", [])),
        gotchas=_bullet_list(sections.get("GOTCHAS", [])),
        verification_guidance=_bullet_list(sections.get("VERIFICATION_GUIDANCE", [])),
    )


def _split_sections(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        if line.startswith("## "):
            current = line[3:].strip()
            sections.setdefault(current, [])
            continue
        if current is None:
            continue
        sections[current].append(line)
    return sections


def _single_line(lines: list[str]) -> str:
    for line in lines:
        stripped = line.strip()
        if stripped:
            return stripped
    return ""


def _bullet_list(lines: list[str]) -> list[str]:
    items: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("- "):
            stripped = stripped[2:].strip()
        if stripped:
            items.append(stripped)
    return _dedupe(items)


def _raw_block(lines: list[str]) -> str:
    while lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return "\n".join(lines)


def _directory_map(lines: list[str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("- "):
            stripped = stripped[2:].strip()
        if not stripped:
            continue
        if " -- " in stripped:
            key, value = stripped.split(" -- ", 1)
        elif ":" in stripped:
            key, value = stripped.split(":", 1)
        else:
            continue
        key = key.strip().rstrip("/")
        value = value.strip()
        if key and value:
            mapping[key] = value
    return mapping


def _dedupe(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        out.append(value)
    return out
