from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from mybot.app.skills_loader import SKILL_FILENAME, list_skill_entries


@dataclass(frozen=True)
class MatchedSkill:
    name: str
    reason: str
    priority: int = 0
    path: Path | None = None


@dataclass(frozen=True)
class SkillMatchResult:
    skills: list[MatchedSkill] = field(default_factory=list)
    only_base_skill: bool = True

    @property
    def names(self) -> list[str]:
        return [skill.name for skill in self.skills]


def _parse_frontmatter_lists(raw: str) -> dict[str, object]:
    if not raw.startswith("---"):
        return {}
    match = re.match(r"^---\n(.*?)\n---\n", raw, re.DOTALL)
    if not match:
        return {}
    meta: dict[str, object] = {}
    current_key: str | None = None
    parent_key: str | None = None
    current_values: list[str] = []
    for line in match.group(1).splitlines():
        if not line.strip():
            continue
        if line.startswith("    ") and line.strip().startswith("-") and current_key:
            current_values.append(line.strip()[1:].strip().strip('"\''))
            meta[current_key] = list(current_values)
            continue
        if line.startswith("  ") and ":" in line and parent_key == "match":
            nested_key, nested_value = line.strip().split(":", 1)
            nested_key = nested_key.strip()
            nested_value = nested_value.strip().strip('"\'')
            current_key = nested_key
            current_values = []
            meta[nested_key] = nested_value if nested_value else []
            continue
        current_key = None
        current_values = []
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip().strip('"\'')
        parent_key = key if not value else None
        if value:
            meta[key] = value
        else:
            current_key = key
            meta[key] = []
    return meta


def _flatten_match_terms(meta: dict[str, object]) -> list[str]:
    terms: list[str] = []
    for key in ("keywords", "patterns", "domains"):
        value = meta.get(key)
        if isinstance(value, list):
            terms.extend(str(item).strip() for item in value if str(item).strip())
    return terms


def _priority(meta: dict[str, object]) -> int:
    raw = meta.get("priority")
    try:
        return int(raw) if raw is not None else 0
    except Exception:
        return 0


def match_skills(workdir: Path, requirement: str, *, max_business_skills: int = 3) -> SkillMatchResult:
    lowered = requirement.lower()
    matches: list[MatchedSkill] = [MatchedSkill(name="coding-flow", reason="base workflow skill", priority=0)]
    business: list[MatchedSkill] = []
    for entry in list_skill_entries(workdir):
        if entry.name == "coding-flow":
            continue
        path = entry.path / SKILL_FILENAME
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            continue
        meta = _parse_frontmatter_lists(raw)
        terms = _flatten_match_terms(meta)
        hit = next((term for term in terms if term.lower() in lowered), None)
        if hit:
            business.append(MatchedSkill(name=entry.name, reason=f"matched term: {hit}", priority=_priority(meta), path=entry.path))
    business.sort(key=lambda skill: (-skill.priority, skill.name.lower()))
    matches.extend(business[:max_business_skills])
    return SkillMatchResult(skills=matches, only_base_skill=not business)


def looks_like_reusable_pattern(requirement: str) -> bool:
    tokens = [
        "权限",
        "排序",
        "筛选",
        "状态",
        "置顶",
        "草稿",
        "审核",
        "点赞",
        "幂等",
        "前后端",
        "接口",
        "数据库",
        "字段",
        "持久化",
        "pinned",
        "draft",
        "permission",
        "ranking",
        "filter",
    ]
    lowered = requirement.lower()
    return any(token.lower() in lowered for token in tokens)
