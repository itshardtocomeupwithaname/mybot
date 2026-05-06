from pathlib import Path

from mybot.app import skills_loader


def test_build_skills_summary_uses_frontmatter_description(tmp_workdir: Path):
    skill_dir = tmp_workdir / "skills" / "demo"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\ndescription: Demo skill\n---\n\nBody text\n",
        encoding="utf-8",
    )

    summary = skills_loader.build_skills_summary(tmp_workdir)

    assert "<name>demo</name>" in summary
    assert "<description>Demo skill</description>" in summary


def test_workspace_skill_overrides_bundled_skill(monkeypatch, tmp_path: Path, tmp_workdir: Path):
    bundled_root = tmp_path / "bundled"
    bundled_skill = bundled_root / "demo"
    bundled_skill.mkdir(parents=True)
    (bundled_skill / "SKILL.md").write_text("Bundled description\n", encoding="utf-8")

    workspace_skill = tmp_workdir / "skills" / "demo"
    workspace_skill.mkdir(parents=True)
    (workspace_skill / "SKILL.md").write_text("Workspace description\n", encoding="utf-8")

    monkeypatch.setattr(skills_loader, "BUNDLED_SKILLS_DIR", bundled_root)

    entries = skills_loader.list_skill_entries(tmp_workdir)
    summary = skills_loader.build_skills_summary(tmp_workdir)

    assert entries == [("demo", workspace_skill)]
    assert "Workspace description" in summary
    assert "Bundled description" not in summary
