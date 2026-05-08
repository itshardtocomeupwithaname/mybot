from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from mybot.app.config import Settings
from mybot.llm.adapter import LLMClient
from mybot.runtime.subagent import SubagentManager

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class LLMAnalysisResult:
    project_overview: str = ""
    commands: str = ""
    architecture: str = ""
    workflows: str = ""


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
    return """Analyze this repository and create a concise AGENTS.md for future coding-agent sessions.

Use tools proactively:
- Use glob to discover the repo structure, config files, and source files.
- Use read_file on README.md, CONTRIBUTING.md, package.json, pyproject.toml, requirements.txt, Makefile, docker-compose files, existing AGENTS.md/CLAUDE.md, .cursorrules, .windsurfrules, and likely entry points you discover.
- Use grep to identify frameworks, entry points, test patterns, response conventions, naming patterns, generated files, and operational gotchas.
- Use bash only when it helps confirm real commands or structure.

Target under 200 lines; prefer 40-100 lines when possible.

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

Return your final answer in this EXACT structure. Keep each item concise and factual.

## PROJECT_OVERVIEW
<bullets or short paragraphs>

## COMMANDS
<bullets grouped by purpose, include working directories when relevant>

## ARCHITECTURE
<bullets grouped by directory or subsystem, include entry points for common changes>

## WORKFLOWS
<bullets covering conventions, verification, gotchas, and paths needing special care>

Only include information you can support from files you inspected. Do not guess."""


def parse_analysis_response(text: str) -> LLMAnalysisResult:
    if not text.strip():
        return LLMAnalysisResult()

    sections = _split_sections(text)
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
        if line.startswith("## "):
            current = line[3:].strip()
            sections.setdefault(current, [])
            continue
        if current is None:
            continue
        sections[current].append(line)
    return sections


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
