from pathlib import Path

from mybot.app import config
from mybot.workflow.skills import looks_like_reusable_pattern, match_skills


def test_match_skills_always_includes_coding_flow(monkeypatch, tmp_path: Path):
    user_root = tmp_path / "user-skills"
    monkeypatch.setattr(config, "user_skills_dir", lambda: user_root)

    result = match_skills(tmp_path, "普通展示需求")

    assert result.names == ["coding-flow"]
    assert result.only_base_skill is True


def test_match_skills_uses_workspace_skill_keywords(monkeypatch, tmp_path: Path):
    user_root = tmp_path / "user-skills"
    monkeypatch.setattr(config, "user_skills_dir", lambda: user_root)
    skill_dir = tmp_path / "skills" / "conduit-state-transition"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        """---
name: conduit-state-transition
description: State transition skill
keywords:
  - 置顶
  - 草稿
priority: 80
---

## Clarify Guidance
Ask about state transitions.
""",
        encoding="utf-8",
    )

    result = match_skills(tmp_path, "文章支持置顶")

    assert result.names == ["coding-flow", "conduit-state-transition"]
    assert result.only_base_skill is False


def test_match_skills_uses_nested_match_keywords(monkeypatch, tmp_path: Path):
    user_root = tmp_path / "user-skills"
    monkeypatch.setattr(config, "user_skills_dir", lambda: user_root)
    skill_dir = tmp_path / "skills" / "conduit-ranking"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        """---
name: conduit-ranking
description: Ranking skill
match:
  keywords:
    - 优先展示
  patterns:
    - ranking
priority: 90
---

## Plan Guidance
Handle ranking.
""",
        encoding="utf-8",
    )

    result = match_skills(tmp_path, "置顶文章优先展示")

    assert result.names == ["coding-flow", "conduit-ranking"]


def test_looks_like_reusable_pattern_detects_cross_stack_signal():
    assert looks_like_reusable_pattern("文章新增封面图字段，前后端都支持") is True
    assert looks_like_reusable_pattern("按钮文案改一下") is False
