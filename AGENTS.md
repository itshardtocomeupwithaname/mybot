wzc

## Commands

| Action | Command |
|--------|---------|
| Install editable | `pip install -e . --no-build-isolation` |
| Run REPL | `mybot` |
| Init config | `mybot init` |
| Run all tests | `pytest` |
| Run local_swebench eval (50 tasks) | `python -m mybot.eval --suite local_swebench` |
| Run eval single suite | `python -m mybot.eval --task-id <id>` |
| Remote QQ service | `mybot serve` |

## Architecture

Core agent loop: `src/mybot/runtime/agent.py:agent_loop()`. CLI in `src/mybot/cli/commands.py`, eval in `src/mybot/eval/cli.py`. Three-layer compaction: micro/auto/manual in `src/mybot/compaction/`. Tools registry at `src/mybot/tools/registry.py`.

## Current Eval

50 tasks (SWE-bench style, local offline) under `eval/suites/local_swebench/`. Run with `python -m mybot.eval --suite local_swebench`. Results go to `eval/results/<timestamp>-<model>/`.

## Constraints

- File tools restricted to `workdir`; no `..` traversal allowed
- Model profile configured via `mybot init` or `~/.mybot/config.json`
- Do not modify `AGENT.md` (uppercase) manually — it is auto-maintained
