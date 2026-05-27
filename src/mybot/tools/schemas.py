"""LLM tool schema declarations.

These schemas are passed to the LLM API so the model knows what tools are
available and how to call them.  They must be dicts with ``name``,
``description``, and ``input_schema`` keys.
"""

from __future__ import annotations

from typing import Any

# Sub-agent cannot call compact or recurse into run_subagent.
_SUBAGENT_EXCLUDED_NAMES = frozenset(
    {"compact", "run_subagent", "read_user_profile", "update_user_profile"}
)

TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_tools",
        "description": "List the tools currently available in this mybot session. Call this when the user asks what tools are available or when tool availability is uncertain.",
        "input_schema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "bash",
        "description": "Run a shell command. Set background=true for long-running processes (dev servers, watchers) — returns immediately with PID and log path.",
        "input_schema": {
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "background": {
                    "type": "boolean",
                    "description": "If true, run command in background (no timeout, returns PID). Use for dev servers, watchers, and other long-running processes.",
                },
                "name": {
                    "type": "string",
                    "description": "Optional label for the background process (only used when background=true).",
                },
            },
            "required": ["command"],
        },
    },
    {
        "name": "read_file",
        "description": (
            "Read a file with optional line window and line numbers. By default this returns up to 2000 lines. "
            "Files inside the current workspace are read directly; outside-workspace paths require explicit user approval before reading. "
            "If the output says End of file, do not reread the same range; use the previous result and proceed. "
            "Use a larger offset only when the output says more lines are not shown. Avoid tiny repeated slices."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "offset": {
                    "type": "integer",
                    "description": "1-based starting line number (default 1)",
                },
                "limit": {"type": "integer"},
                "show_line_numbers": {
                    "type": "boolean",
                    "description": "Whether to prefix each returned line with its line number",
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "Write content to file.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "replace_in_file",
        "description": "Replace exact text in a file with strict match-count checks.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_text": {"type": "string"},
                "new_text": {"type": "string"},
                "expected_count": {
                    "type": "integer",
                    "description": "Require exactly this many matches before replacing",
                },
                "replace_all": {
                    "type": "boolean",
                    "description": "Replace every match instead of a single match",
                },
            },
            "required": ["path", "old_text", "new_text"],
        },
    },
    {
        "name": "read_user_profile",
        "description": "Read the global USER.md profile from the user's mybot state directory, creating it from the template if missing.",
        "input_schema": {
            "type": "object",
            "properties": {
                "offset": {
                    "type": "integer",
                    "description": "1-based starting line number (default 1)",
                },
                "limit": {"type": "integer"},
                "show_line_numbers": {
                    "type": "boolean",
                    "description": "Whether to prefix each returned line with its line number",
                },
            },
        },
    },
    {
        "name": "update_user_profile",
        "description": "Update the global USER.md profile using strict exact-text replacement. Use only for durable user preferences or context, not one-off task details.",
        "input_schema": {
            "type": "object",
            "properties": {
                "old_text": {"type": "string"},
                "new_text": {"type": "string"},
                "expected_count": {
                    "type": "integer",
                    "description": "Require exactly this many matches before replacing",
                },
                "replace_all": {
                    "type": "boolean",
                    "description": "Replace every match instead of a single match",
                },
            },
            "required": ["old_text", "new_text"],
        },
    },
    {
        "name": "list_skills",
        "description": "List currently available project and user skills. Call this when a task may benefit from a skill and you are not certain which skills are available.",
        "input_schema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "read_skill",
        "description": "Read a project or user skill resource by skill name. Use this instead of read_file for skills. Skills may reference additional resources under references/, scripts/, or assets/. After reading a skill, follow its workflow, gates, verification rules, and final output/report format for the current task.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "resource": {
                    "type": "string",
                    "description": "Relative path inside the skill directory (default SKILL.md).",
                },
                "offset": {
                    "type": "integer",
                    "description": "1-based starting line number (default 1)",
                },
                "limit": {"type": "integer"},
                "show_line_numbers": {
                    "type": "boolean",
                    "description": "Whether to prefix each returned line with its line number",
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "apply_patch",
        "description": (
            "Apply a file-oriented patch under the workspace. Use for precise code edits instead of "
            "rewriting whole files. Supports Add File, Delete File, and Update File hunks. "
            "Required format examples: "
            "*** Begin Patch\n"
            "*** Update File: path/to/file\n"
            "@@\n"
            "-old line\n"
            "+new line\n"
            "*** End Patch\n"
            "For a new file: "
            "*** Begin Patch\n"
            "*** Add File: path/to/file\n"
            "+line 1\n"
            "+line 2\n"
            "*** End Patch\n"
            "For a delete: "
            "*** Begin Patch\n"
            "*** Delete File: path/to/file\n"
            "*** End Patch\n"
            "The first line must be exactly *** Begin Patch. Each file operation line must start with "
            "*** Add File:, *** Update File:, or *** Delete File:. Update File requires a colon after File. "
            "The last line must be exactly *** End Patch."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "patch": {
                    "type": "string",
                    "description": "Patch text wrapped in *** Begin Patch / *** End Patch.",
                },
            },
            "required": ["patch"],
        },
    },
    {
        "name": "glob",
        "description": "Match file paths by glob pattern under a workspace subdirectory.",
        "input_schema": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "path": {
                    "type": "string",
                    "description": "Subdirectory to search in (default workspace root).",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Maximum number of paths to return.",
                },
                "include_dirs": {
                    "type": "boolean",
                    "description": "If true, include directory entries in the result, not only files.",
                },
            },
            "required": ["pattern"],
        },
    },
    {
        "name": "grep",
        "description": "Search file contents by regex with include/exclude filters and optional context.",
        "input_schema": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "path": {
                    "type": "string",
                    "description": "Subdirectory to search in (default workspace root).",
                },
                "include": {
                    "type": "string",
                    "description": "Glob pattern for files to include (e.g. *.py).",
                },
                "exclude": {
                    "type": "string",
                    "description": "Glob pattern for files to exclude.",
                },
                "case_sensitive": {"type": "boolean"},
                "max_matches": {
                    "type": "integer",
                    "description": "Maximum number of matched lines to return.",
                },
                "context": {
                    "type": "integer",
                    "description": "Number of context lines before and after each match.",
                },
            },
            "required": ["pattern"],
        },
    },
    {
        "name": "web_search",
        "description": "Keyword web search (Tavily when configured, otherwise ddgs; titles, snippets, links).",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "max_results": {
                    "type": "integer",
                    "description": "Maximum number of search results to return.",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "web_fetch",
        "description": "Fetch http(s) URL body as readable text.",
        "input_schema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "max_chars": {
                    "type": "integer",
                    "description": "Truncate response body to this many characters.",
                },
            },
            "required": ["url"],
        },
    },
]


RUN_SUBAGENT_TOOL: dict[str, Any] = {
    "name": "run_subagent",
    "description": (
        "Delegate a self-contained sub-task to an isolated worker with a **fresh context** (no parent chat history). "
        "The worker has bash, file, and web tools under the same workspace but **cannot** call compact or nest "
        "run_subagent. Use for exploration or multi-step investigation that would clutter the main thread; each call "
        "costs extra API rounds. Pass a clear **task** string; the tool returns a **text summary** only."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "task": {
                "type": "string",
                "description": "Instructions for the sub-worker (goal, constraints, what to report back).",
            },
        },
        "required": ["task"],
    },
}
