# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

MyBot is a Python CLI chatbot that wraps the Anthropic Messages API with a Rich-powered REPL, tool execution, context compaction, and session management.

## Setup & Run

```bash
conda create -n mybot python=3.11 -y
conda activate mybot
pip install -e .

mybot              # Interactive REPL
mybot init         # Config wizard (model_id, API key, base_url)
mybot -c ./cfg.json  # Custom config path
python -m mybot.cli  # Alternative entry
```

Config lives at `~/.mybot/config.json`. See `config.example.json` for options.

No test suite, linter, or CI is configured.

## Architecture

### Core Loop

`cli.py` drives the REPL. On each user input it calls `agent.py:agent_loop()`, which:
1. Runs micro-compaction (Layer 1 — truncates old tool_result text)
2. Checks token count; if over threshold, auto-compacts (Layer 2 — summarizes older turns via a separate LLM call, saves to `workdir/history/`)
3. Streams a response from `client.messages.stream()`
4. If `stop_reason == "tool_use"`, executes tools and loops back to step 1

### Key Modules

| Module | Role |
|---|---|
| `cli.py` | Typer app, REPL, session switching (`/session list/new/N`) |
| `agent.py` | Core agent loop, tool dispatch, compaction triggers |
| `config.py` | `Settings` dataclass, config JSON I/O, `system_prompt()` builder |
| `session.py` | `SessionManager` — JSONL persistence under `workdir/sessions/` (atomic writes via tmp+rename) |
| `subagent.py` | `SubagentManager` — isolated sub-task worker with fresh context (no streaming, no nested subagents) |
| `compaction/estimate.py` | `count_input_tokens()` via Anthropic count_tokens API |
| `compaction/micro.py` | Layer 1: replace old tool_result content with placeholders |
| `compaction/auto.py` | Layer 2/3: summarize older turns, save to history, advance cursor |
| `tools/definitions.py` | Tool schemas (Anthropic format), `build_tool_registry()` |
| `tools/paths.py` | `safe_path()` — sandbox all filesystem access under workdir, rejects `..` |
| `tools/shell.py` | `run_bash()` — foreground (60s timeout) and `background=true` mode for long-running processes; background registry via `bg_registry.py` |
| `tools/bg_registry.py` | Minimal background process registry (PID/command/log path in JSON) |
| `tools/filesystem.py` | `run_read/run_write/run_edit` — file I/O via `safe_path()` |
| `tools/web.py` | DuckDuckGo search (`ddgs`) and web fetch |
| `skills_loader.py` | Discover skills in `workdir/skills/*/SKILL.md`, sync bundled skills, inject XML summary into system prompt |
| `steering_sync.py` | Copy SOUL.md/AGENTS.md/TOOLS.md/USER.md templates into workdir on startup (never overwrite) |
| `llm/client.py` | Anthropic client factory (handles base_url, env var cleanup) |

### System Prompt Construction

`config.py:system_prompt()` builds the prompt fresh each REPL turn. It includes:
- Platform policy (Windows vs POSIX), current time, workspace info
- Tool table and guidelines
- Steering files from workdir: SOUL.md, AGENTS.md, TOOLS.md, USER.md
- Skills XML summary from `skills_loader.py`

### Compaction Strategy

Three layers keep context within token limits:
- **Micro** — old tool_result text replaced with short placeholders, keeps most recent N intact
- **Auto** — when tokens exceed `token_threshold`, summarize older segments via LLM call, persist to `workdir/history/<session>.md`
- **Manual** — model calls the `compact` tool, triggers same auto-compaction logic

### File Layout Conventions

- Source: `src/mybot/`
- Templates (seeded into workdir on first run): `src/mybot/templates/`
- Bundled skills (synced to workdir): `src/mybot/bundled_skills/`
- At runtime, workdir (`~/.mybot/workspace` by default) holds sessions/, skills/, services/logs/, history/, and steering markdown files

## Conventions

- Comments and docstrings are a mix of Chinese and English
- All filesystem tools are sandboxed under workdir via `safe_path()` — path traversal (`..`) is rejected
- Session and background registry writes are atomic (write to `.tmp`, then `os.replace()`)
- Background bash processes use `DETACHED_PROCESS` (Windows) or `start_new_session` (POSIX) to detach from the REPL
