---
description: "Search, install, list, and update third-party skills from the ClawHub registry into the sandbox. Use when the user wants to find/install/update skills, or explore what is available on ClawHub. Core: npx clawhub with --workdir set to the mybot workdir."
homepage: https://clawhub.ai
requires_bins: npx
---

# ClawHub

Public skill registry for AI agents. Search by natural language (vector search).

## mybot workdir

ClawHub’s `--workdir` must be the **mybot sandbox root** (same path as in the system prompt under **Workspace (sandbox root)**). Installed skills appear under `<workdir>/skills/<slug>/`.

Example (replace with the actual workspace path from config):

```bash
WORKDIR="/path/from/config/workdir"
npx --yes clawhub@latest search "web scraping" --limit 5
npx --yes clawhub@latest install <slug> --workdir "$WORKDIR"
```

On Windows PowerShell you can use `$env:WORKDIR = "C:\Users\you\.mybot\workspace"` then pass `--workdir $env:WORKDIR`.

## When to use

Use this skill when the user asks any of:
- "find a skill for …"
- "search for skills"
- "install a skill"
- "what skills are available?"
- "update my skills"

## Search

```bash
npx --yes clawhub@latest search "web scraping" --limit 5
```

## Install

```bash
npx --yes clawhub@latest install <slug> --workdir "$WORKDIR"
```

Replace `<slug>` with the skill name from search results. Skills are placed under `$WORKDIR/skills/` (same layout as mybot workspace skills).

## Update

```bash
npx --yes clawhub@latest update --all --workdir "$WORKDIR"
```

## List installed

```bash
npx --yes clawhub@latest list --workdir "$WORKDIR"
```

## Notes

- Requires **Node.js** (`npx` ships with npm).
- No API key needed for search and install.
- Login (`npx --yes clawhub@latest login`) is only required for publishing.
- Always pass `--workdir` pointing at the mybot **workdir**, or installs go to the wrong tree.
- After install, a new REPL session may be needed for the skills index to refresh.
