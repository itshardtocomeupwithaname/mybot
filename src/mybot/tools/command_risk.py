from __future__ import annotations

import re
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class CommandRisk:
    action: str
    categories: list[str]
    reasons: list[str]
    normalized_command: str
    platform: str


@dataclass(frozen=True)
class _Rule:
    category: str
    action: str
    reason: str
    platforms: tuple[str, ...]
    pattern: str


_COMMON_RULES = (
    _Rule("remote_exec", "ask", "download-and-execute pipeline detected", ("windows", "posix"), r"\bcurl\b.*\|\s*(sh|bash)\b"),
    _Rule("remote_exec", "ask", "download-and-execute pipeline detected", ("windows", "posix"), r"\bwget\b.*\|\s*(sh|bash)\b"),
    _Rule("remote_exec", "ask", "powershell invoke-expression detected", ("windows",), r"\biex\b|\binvoke-expression\b"),
)

_WINDOWS_RULES = (
    _Rule("delete", "ask", "recursive delete command detected", ("windows",), r"\b(del|erase)\b"),
    _Rule("delete", "ask", "recursive directory removal detected", ("windows",), r"\b(rd|rmdir)\b.*(?:^|\s)/s\b"),
    _Rule("delete", "ask", "powershell delete command detected", ("windows",), r"\bremove-item\b.*(?:-recurse|-force)\b"),
    _Rule("shutdown", "ask", "shutdown or reboot command detected", ("windows",), r"\bshutdown\b|\brestart-computer\b|\bstop-computer\b|\blogoff\b"),
    _Rule("privilege", "ask", "privilege escalation command detected", ("windows",), r"\brunas\b|\bstart-process\b.*-verb\s+runas\b"),
    _Rule("process_kill", "ask", "forceful process termination detected", ("windows",), r"\btaskkill\b.*(?:^|\s)/f\b|\bstop-process\b.*-force\b"),
    _Rule("disk", "deny", "disk formatting command detected", ("windows",), r"\bformat\b|\bformat-volume\b|\bclear-disk\b|\bdiskpart\b"),
)

_POSIX_RULES = (
    _Rule("delete", "ask", "recursive delete command detected", ("posix",), r"\brm\b.*(?:^|\s)-r[f]?\b"),
    _Rule("delete", "ask", "delete command detected", ("posix",), r"\bfind\b.*\s-delete\b|\bunlink\b"),
    _Rule("shutdown", "ask", "shutdown or reboot command detected", ("posix",), r"\bshutdown\b|\breboot\b|\bhalt\b|\bpoweroff\b|\bsystemctl\b\s+(reboot|poweroff)\b"),
    _Rule("privilege", "ask", "privilege escalation command detected", ("posix",), r"\bsudo\b|\bsu\b(?:\s|$)"),
    _Rule("process_kill", "ask", "forceful process termination detected", ("posix",), r"\bkill\b.*(?:^|\s)-9\b|\bpkill\b|\bkillall\b"),
    _Rule("disk", "deny", "disk formatting command detected", ("posix",), r"\bmkfs(?:\.[\w-]+)?\b|\bfdisk\b|\bparted\b|\bwipefs\b"),
    _Rule("disk", "deny", "raw device write detected", ("posix",), r"\bdd\b.*\bof=/dev/"),
)

_WRAPPER_PREFIXES = (
    "powershell -command ",
    "pwsh -command ",
    "cmd /c ",
    "bash -lc ",
    "sh -c ",
)


def assess_command_risk(command: str, *, platform: str | None = None) -> CommandRisk:
    original = str(command or "").strip()
    normalized = _normalize_command(original)
    detected_platform = _detect_platform(original, platform)
    candidates = _candidate_commands(original)
    matches: list[_Rule] = []
    for candidate in candidates:
        candidate_norm = _normalize_command(candidate)
        for rule in (*_COMMON_RULES, *_WINDOWS_RULES, *_POSIX_RULES):
            if detected_platform not in rule.platforms:
                continue
            if re.search(rule.pattern, candidate_norm, flags=re.IGNORECASE):
                matches.append(rule)

    if not matches:
        return CommandRisk(
            action="allow",
            categories=[],
            reasons=[],
            normalized_command=normalized,
            platform=detected_platform,
        )

    action = "deny" if any(rule.action == "deny" for rule in matches) else "ask"
    categories = list(dict.fromkeys(rule.category for rule in matches))
    reasons = list(dict.fromkeys(rule.reason for rule in matches))
    return CommandRisk(
        action=action,
        categories=categories,
        reasons=reasons,
        normalized_command=normalized,
        platform=detected_platform,
    )


def _normalize_command(command: str) -> str:
    text = str(command or "").strip()
    text = re.sub(r"\s+", " ", text)
    return text.lower()


def _detect_platform(command: str, platform: str | None) -> str:
    if platform in {"windows", "posix"}:
        return platform
    lowered = _normalize_command(command)
    if lowered.startswith(("powershell ", "pwsh ", "cmd /c ")):
        return "windows"
    if re.search(
        r"\b(sudo|su|rm|mkfs(?:\.[\w-]+)?|fdisk|parted|wipefs|systemctl|reboot|poweroff|halt|bash|sh|pkill|killall)\b|/dev/",
        lowered,
        flags=re.IGNORECASE,
    ):
        return "posix"
    if sys.platform == "win32":
        return "windows"
    return "posix"


def _candidate_commands(command: str) -> list[str]:
    candidates = [command]
    current = command
    while True:
        nested = _extract_wrapped_command(current)
        if not nested or nested in candidates:
            break
        candidates.append(nested)
        current = nested
    return candidates


def _extract_wrapped_command(command: str) -> str | None:
    lowered = _normalize_command(command)
    for prefix in _WRAPPER_PREFIXES:
        if lowered.startswith(prefix):
            inner = command[len(prefix):].strip()
            return _strip_outer_quotes(inner)
    return None


def _strip_outer_quotes(text: str) -> str:
    s = text.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in {'"', "'"}:
        return s[1:-1].strip()
    return s
