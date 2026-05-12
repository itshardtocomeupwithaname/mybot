from __future__ import annotations

from typing import Any


def run_list_tools(tools: list[dict[str, Any]]) -> str:
    builtin_rows: list[str] = []
    mcp_rows: list[str] = []

    for tool in tools:
        name = str(tool.get("name") or "").strip()
        if not name:
            continue
        description = " ".join(str(tool.get("description") or "").split())
        row = f"- {name}: {description}" if description else f"- {name}"
        if name.startswith("mcp__"):
            mcp_rows.append(row)
        else:
            builtin_rows.append(row)

    sections = ["Available tools in this session:"]
    if builtin_rows:
        sections.append("\n[builtin]")
        sections.extend(builtin_rows)
    if mcp_rows:
        sections.append("\n[mcp]")
        sections.extend(mcp_rows)
    return "\n".join(sections)
