# mybot — Local-first AI Coding Agent

`mybot` is a **local-first AI coding agent** designed to autonomously perform real-world software engineering tasks within a sandboxed workspace. It orchestrates LLM interactions, executes shell/filesystem/search/web tools, manages long sessions via three-layer context compaction, supports Plan/Build dual-mode interaction, and includes a built-in task-based evaluation framework.

## Features

- **Local-first** — Runs locally; workspace, sessions, history, and steering files are persisted and auditable on disk
- **Sandboxed tools** — Path operations restricted to `workdir`; no `..` traversal allowed
- **Three-layer compaction** — Micro (placeholder replacement), Auto (summary), Manual (model-triggered) — mitigates token bloat in long sessions
- **Plan / Build modes** — `Tab` toggles between planning and execution; plan mode generates proposals, build mode executes approved plans
- **Session persistence** — Multi-session management with JSONL storage, title clipping, session switching
- **Extensible runtime** — MCP server support, bundled skills, subagent isolation, QQ remote transport
- **Task-based evaluation** — Suite-based eval runner with automatic checks, result reports, and SWE-bench adapter
- **Rate-limit resilience** — Exponential backoff + jitter retry across all LLM providers
- **Multi-provider** — Anthropic Messages API and OpenAI-compatible API via a unified adapter layer
- **Tested** — 319+ pytest tests across unit, behavior, integration, and smoke layers

## Quick Start

### Requirements

- Python **>= 3.10**
- Valid Anthropic API key or OpenAI-compatible endpoint

### Install & Run

```bash
pip install -e . --no-build-isolation
mybot init    # interactive config wizard
mybot         # enter REPL
```

### REPL Slash Commands

| Command | Action |
|---------|--------|
| `/help` | Show help |
| `/status` | Show mode, session, workdir, model |
| `/init` | Generate/refresh `AGENTS.md` via subagent analysis |
| `/model` | View/switch/add model profiles |
| `/plan` | Switch to plan mode |
| `/build` | Switch to build mode (approves draft plan) |
| `/clear-plan` | Clear current plan |
| `/new` | Start new session |
| `/session` | List/switch sessions |
| `/compact` | Manually trigger context compaction |
| `/mcp` | Show MCP server status |

### Headless Mode

```bash
python -m mybot.cli run-task --task "add logging to src/main.py"
mybot -c ./custom-config.json
mybot serve    # start QQ remote service
mybot doctor   # check config, dependencies, API connectivity
```

## Configuration

Config file at `~/.mybot/config.json` (Windows: `%USERPROFILE%\.mybot\config.json`). Custom path via `mybot -c <path>`.

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `active_model` | string | `""` | Active model profile name |
| `models` | object | `{}` | Map of model profiles (api_type, model_id, api_key, base_url) |
| `workdir` | string | `""` | Sandboxed workspace directory |
| `state_dir` | string | `""` | Project state directory (`~/.mybot/projects/<id>`) |
| `token_threshold` | int | `400000` | Auto-compaction trigger threshold |
| `max_tokens` | int | `32768` | Max LLM response tokens |
| `stream_output` | bool | `true` | Stream LLM text output |
| `web_search_provider` | string | `"auto"` | `auto`, `tavily`, or `ddgs` |

See [`config.example.json`](config.example.json) for a complete example.

## Architecture

```
User / QQ Transport
        |
        v
   Typer + REPL (prompt_toolkit)
        |
        v
     Agent Loop (runtime/agent.py)
        |
        +--> Session / History / Compaction
        |
        +--> Tool Registry (15 tools)
        |      |- shell, filesystem, search
        |      |- web, patch, skills
        |      |- subagent, compact, mcp
        |
        +--> MCP Manager / Skills / Steering
        |
        `--> LLM Adapter (Anthropic / OpenAI)
                  `- Rate-limit retry (exp backoff, max 3)

Separate path:
Eval Runner -> isolated task workspace -> agent execution -> checks -> report
```

### Key Modules

| Module | Path | Responsibility |
|--------|------|----------------|
| `runtime/agent.py` | Core agent loop — orchestrates streaming, tool execution, retry, interrupt handling |
| `cli/commands.py` | Typer app, REPL loop, slash command dispatch, session/mode management |
| `app/config.py` | Settings dataclass, config loading/resolution, path management |
| `app/prompt.py` | System prompt assembly — runtime info, tool descriptions, steering, user profile |
| `llm/` | Provider abstraction — AnthropicAdapter, OpenAIAdapter, retry logic, client factory |
| `tools/` | 15 tool implementations, schema definitions, path sandbox, command risk assessment |
| `compaction/` | Micro (placeholder), Auto (summary), Estimate (token counting) |
| `planning/` | Intent classification, structured planner, plan progress tracking |
| `sessions/` | JSONL session persistence, manager, multi-session switching |
| `eval/` | Suite-based evaluation — loader, runner, checks, task types, report generation, SWE-bench adapter |
| `remote/` | MCP manager (stdio/http), QQ remote service bootstrap |

## Tools

Agent can invoke these tools within the sandboxed `workdir`:

| Tool | Purpose |
|------|---------|
| `bash` | Execute shell commands in `workdir` |
| `read_file` | Read file by window with line numbers |
| `write_file` | Write/overwrite files |
| `replace_in_file` | Exact string replacement |
| `apply_patch` | Add/delete/update files via patch |
| `glob` | Find files by path pattern |
| `grep` | Search file contents by regex |
| `web_search` | Tavily / DuckDuckGo search |
| `web_fetch` | HTTP fetch + BeautifulSoup parsing |
| `compact` | Request manual context compaction |
| `subagent` | Launch isolated sub-worker with fresh context |
| `list_skills` / `read_skill` | List and read skill files |
| `read_user_profile` / `update_user_profile` | Read/write user profile |

## Plan / Build Modes

Two interaction modes toggled via `Tab`:

- **Build** (default) — Executes tools, modifies files, runs commands. Approved plans are injected into system prompt as execution guides.
- **Plan** — Generates proposals without executing code changes. Plan state flows: `draft → approved → consumed`.

Workflow: `Tab` → plan mode → describe requirements → review generated plan → `Tab` or `/build` → execute.

## Context Compaction

Three layers combat token bloat in long sessions:

1. **Micro** — Replaces old large `tool_result` blocks with short placeholders before each request; keeps recent results verbatim
2. **Auto** — When `count_tokens > token_threshold`, summarizes older turns to `state_dir/history/*.md`
3. **Manual** — Model calls `compact` tool to trigger the same summarization flow

## Evaluation

### Built-in Eval Runner

```
python -m mybot.eval                        # run all suites
python -m mybot.eval --suite local_swebench # run specific suite
python -m mybot.eval --task-id <id>         # run single task
```

- Suites live in `eval/suites/`, each with `task.json` and optional `seed/`
- Results output to `eval/results/<timestamp>-<model>/report.json` + `report.md`
- 13 check types: `file_exists`, `file_contains`, `command`, `answer_contains`, `tool_any_of`, `ground_truth_check`, etc.
- 6 execution strategies: `direct_execute`, `inspect_only`, `plan_then_execute`, `plan_then_execute_fixup`, `fixup_strict`, `real_repo_fixup`
- Efficiency guards: duplicate read interception, phase budget control, repeated command detection

### Current Suite

- **local_swebench** — 50 SWE-bench-style local offline tasks. Issue-driven, seed repo with defect, agent modifies source to pass included smoke tests. No GitHub, no Docker, no HuggingFace datasets required.

### Tests

```
pytest    # 319+ tests
```

| Layer | Focus |
|-------|-------|
| Unit (45 files) | Config, paths, tools, compaction, planning, sessions, LLM adapters |
| Behavior (9 files) | Agent loop, tool failures, plan/build flows, CLI handlers |
| Integration (3 files) | Auto compaction, subagent |
| Smoke (3 files) | CLI help, non-interactive no-config |

## Project Structure

```
src/mybot/
├── app/             Config, system prompt, logging, skills loader, steering sync, doctor
├── cli/             Typer CLI, REPL, slash commands, config wizard, plan/session handlers
├── compaction/      Micro, auto, estimate
├── eval/            Suite loader, runner, checks, task types, strategies, report, SWE-bench adapter
├── llm/             Adapter base, Anthropic + OpenAI impl, client factory, model ref, provider policy
├── planning/        Intent classification, structured planner, progress tracking
├── remote/          MCP manager, service bootstrap
├── runtime/         Agent loop, context prep, streaming, tool execution, subagent, token tracker
├── sessions/        JSONL persistence, session manager
├── tools/           Tool registrations, schemas, implementations (shell, filesystem, search, web, patch)
├── transports/      Base transport, QQ transport
├── bundled_skills/  Built-in skill templates (5 packs)
└── templates/       Steering file templates (AGENTS.md, SOUL.md, TOOLS.md, USER.md)
```

Start reading at:

1. `runtime/agent.py` — Agent loop orchestration
2. `cli/commands.py` — REPL, command dispatch, Plan/Build state, session switching
3. `app/config.py` + `app/prompt.py` — Config loading and system prompt assembly
4. `sessions/manager.py` — Session persistence and history organization
5. `llm/adapter.py` + `llm/anthropic_adapter.py` + `llm/openai_adapter.py` — Provider abstraction and rate-limit retry
6. `tools/registry.py` + `tools/schemas.py` — Tool registration and schema definition

## Notes

- Console logging: `WARNING+` by default; file logging: `DEBUG+`
- System prompt includes host local time; CLI rebuilds system prompt before each user turn
- Token usage: shows provider's real usage when available; shows `usage unavailable` for OpenAI-compatible endpoints that don't return usage metadata
- `AGENTS.md` (runtime project rules) is auto-maintained via `/init`; `AGENT.md` (dev onboarding) is separate
- Global user profile at `~/.mybot/USER.md`, read/written via dedicated tools
