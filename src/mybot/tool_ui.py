from __future__ import annotations

from typing import Any

from rich.console import Console
from rich.text import Text

SENSITIVE_KEYS = {
    "api_key",
    "authorization",
    "password",
    "secret",
    "token",
}
_MAX_VALUE_LEN = 80
_MAX_RESULT_LINES = 3
_MAX_RESULT_CHARS = 160


def render_tool_start(console: Console | None, tool_name: str, tool_input: dict[str, Any]) -> None:
    if console is None:
        return
    console.print(_tool_header(tool_name, "running", "cyan"))
    args = summarize_tool_input(tool_input)
    if args:
        console.print(f"[dim]args:[/] {args}", highlight=False)
    console.print("[dim]status:[/] [cyan]running[/]")


def render_tool_finish(
    console: Console | None,
    tool_name: str,
    tool_input: dict[str, Any],
    status: str,
    duration_ms: int,
    output: str,
    error_message: str | None,
) -> None:
    if console is None:
        return
    style = "green" if status == "success" else "red"
    console.print(_tool_header(tool_name, status, style))
    console.print(f"[dim]status:[/] [{style}]{status}[/] [dim]· {duration_ms}ms[/]")
    label = "error" if error_message else "result"
    preview = summarize_tool_output(tool_name, tool_input, output, error_message)
    if preview:
        console.print(f"[dim]{label}:[/] {preview}", highlight=False)


def summarize_tool_input(tool_input: dict[str, Any]) -> str:
    if not tool_input:
        return ""
    parts: list[str] = []
    for key, value in tool_input.items():
        parts.append(f"{key}={_format_arg_value(key, value)}")
    return ", ".join(parts)


def summarize_tool_output(
    tool_name: str,
    tool_input: dict[str, Any],
    output: str,
    error_message: str | None,
) -> str:
    if error_message:
        return _collapse_text(error_message)

    if tool_name == "read_file":
        path = str(tool_input.get("path") or "<unknown>")
        line_count = len(output.splitlines())
        return f"read {line_count} lines from {path}"

    if tool_name == "write_file":
        path = str(tool_input.get("path") or "<unknown>")
        return f"wrote {path}"

    if tool_name == "replace_in_file":
        path = str(tool_input.get("path") or "<unknown>")
        return f"updated {path} · {_collapse_text(output)}"

    if tool_name == "web_fetch":
        url = str(tool_input.get("url") or "<unknown>")
        return f"fetched {url} · {_collapse_text(output)}"

    if tool_name == "web_search":
        lines = [line for line in output.splitlines() if line.strip()]
        return f"returned {len(lines)} lines · {_collapse_text(output)}"

    if tool_name == "compact":
        return "manual compression requested"

    return _collapse_text(output)


def _format_arg_value(key: str, value: Any) -> str:
    if key.lower() in SENSITIVE_KEYS:
        return "(redacted)"
    if isinstance(value, str):
        text = value.replace("\n", " ").strip()
        if len(text) > _MAX_VALUE_LEN:
            return repr(text[:_MAX_VALUE_LEN - 3] + "...")
        return repr(text)
    if isinstance(value, (int, float, bool)) or value is None:
        return repr(value)
    if isinstance(value, list):
        return f"[{len(value)} items]"
    if isinstance(value, dict):
        return f"{{{len(value)} keys}}"
    text = str(value).replace("\n", " ").strip()
    if len(text) > _MAX_VALUE_LEN:
        text = text[:_MAX_VALUE_LEN - 3] + "..."
    return repr(text)


def _collapse_text(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    preview = " | ".join(lines[:_MAX_RESULT_LINES])
    if len(preview) > _MAX_RESULT_CHARS:
        preview = preview[:_MAX_RESULT_CHARS - 3] + "..."
    if len(lines) > _MAX_RESULT_LINES:
        preview += " ..."
    return preview


def _tool_header(tool_name: str, status: str, style: str) -> Text:
    text = Text()
    text.append("[tool] ", style="bold")
    text.append(tool_name, style=f"bold {style}")
    if status:
        text.append(f" ({status})", style="dim")
    return text
