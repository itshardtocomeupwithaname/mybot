from pathlib import Path

from mybot.app import config
from mybot.app import skills_loader


def test_build_skills_summary_uses_user_skill_frontmatter_description(monkeypatch, tmp_path: Path, tmp_workdir: Path):
    user_root = tmp_path / "user-skills"
    skill_dir = user_root / "demo"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\ndescription: Demo skill\n---\n\nBody text\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "user_skills_dir", lambda: user_root)

    summary = skills_loader.build_skills_summary(tmp_workdir)

    assert '<skill source="user" available="true">' in summary
    assert "<name>demo</name>" in summary
    assert "<description>Demo skill</description>" in summary
    assert "<read_with>read_skill</read_with>" in summary
    assert "skills/demo/SKILL.md" not in summary


def test_workspace_skill_overrides_user_skill(monkeypatch, tmp_path: Path, tmp_workdir: Path):
    user_root = tmp_path / "user-skills"
    user_skill = user_root / "demo"
    user_skill.mkdir(parents=True)
    (user_skill / "SKILL.md").write_text("User description\n", encoding="utf-8")

    workspace_skill = tmp_workdir / "skills" / "demo"
    workspace_skill.mkdir(parents=True)
    (workspace_skill / "SKILL.md").write_text("Workspace description\n", encoding="utf-8")
    monkeypatch.setattr(config, "user_skills_dir", lambda: user_root)

    entries = skills_loader.list_skill_entries(tmp_workdir)
    summary = skills_loader.build_skills_summary(tmp_workdir)

    assert entries == [skills_loader.SkillEntry("demo", workspace_skill, "workspace")]
    assert '<skill source="workspace" available="true">' in summary
    assert "Workspace description" in summary
    assert "User description" not in summary


def test_sync_bundled_into_user_skills_copies_when_no_valid_user_skills(tmp_path: Path, monkeypatch):
    bundled_root = tmp_path / "bundled"
    bundled_skill = bundled_root / "demo"
    bundled_skill.mkdir(parents=True)
    (bundled_skill / "SKILL.md").write_text("Bundled\n", encoding="utf-8")
    monkeypatch.setattr(skills_loader, "BUNDLED_SKILLS_DIR", bundled_root)

    user_root = tmp_path / "user-skills"
    skills_loader.sync_bundled_into_user_skills(user_root)

    assert (user_root / "demo" / "SKILL.md").read_text(encoding="utf-8") == "Bundled\n"


def test_sync_bundled_into_user_skills_fills_missing_when_user_has_valid_skill(tmp_path: Path, monkeypatch):
    bundled_root = tmp_path / "bundled"
    bundled_skill = bundled_root / "bundled-demo"
    bundled_skill.mkdir(parents=True)
    (bundled_skill / "SKILL.md").write_text("Bundled\n", encoding="utf-8")
    monkeypatch.setattr(skills_loader, "BUNDLED_SKILLS_DIR", bundled_root)

    user_root = tmp_path / "user-skills"
    user_skill = user_root / "custom"
    user_skill.mkdir(parents=True)
    (user_skill / "SKILL.md").write_text("Custom\n", encoding="utf-8")

    skills_loader.sync_bundled_into_user_skills(user_root)

    assert (user_root / "bundled-demo" / "SKILL.md").read_text(encoding="utf-8") == "Bundled\n"
    assert (user_skill / "SKILL.md").read_text(encoding="utf-8") == "Custom\n"


def test_sync_bundled_into_user_skills_does_not_overwrite_existing_same_name(tmp_path: Path, monkeypatch):
    bundled_root = tmp_path / "bundled"
    bundled_skill = bundled_root / "demo"
    bundled_skill.mkdir(parents=True)
    (bundled_skill / "SKILL.md").write_text("Bundled\n", encoding="utf-8")
    monkeypatch.setattr(skills_loader, "BUNDLED_SKILLS_DIR", bundled_root)

    user_root = tmp_path / "user-skills"
    user_skill = user_root / "demo"
    user_skill.mkdir(parents=True)
    (user_skill / "SKILL.md").write_text("User custom\n", encoding="utf-8")

    skills_loader.sync_bundled_into_user_skills(user_root)

    assert (user_skill / "SKILL.md").read_text(encoding="utf-8") == "User custom\n"


def test_sync_bundled_into_user_skills_copies_when_only_invalid_dirs_exist(tmp_path: Path, monkeypatch):
    bundled_root = tmp_path / "bundled"
    bundled_skill = bundled_root / "demo"
    bundled_skill.mkdir(parents=True)
    (bundled_skill / "SKILL.md").write_text("Bundled\n", encoding="utf-8")
    monkeypatch.setattr(skills_loader, "BUNDLED_SKILLS_DIR", bundled_root)

    user_root = tmp_path / "user-skills"
    (user_root / "invalid").mkdir(parents=True)

    skills_loader.sync_bundled_into_user_skills(user_root)

    assert (user_root / "demo" / "SKILL.md").is_file()


def test_bundled_coding_flow_skill_exists():
    skill_path = skills_loader.BUNDLED_SKILLS_DIR / "coding-flow" / "SKILL.md"

    assert skill_path.is_file()
    text = skill_path.read_text(encoding="utf-8")
    assert "name: coding-flow" in text
    assert "Triage" in text
    assert "Clarify" in text
    assert "Plan" in text
    assert "Locate" in text
    assert "Implement" in text
    assert "Verify" in text
    assert "Submit" in text


def test_bundled_coding_flow_requires_final_report_sections():
    skill_path = skills_loader.BUNDLED_SKILLS_DIR / "coding-flow" / "SKILL.md"
    templates_path = skills_loader.BUNDLED_SKILLS_DIR / "coding-flow" / "references" / "final-report-templates.md"

    text = skill_path.read_text(encoding="utf-8")
    templates = templates_path.read_text(encoding="utf-8")
    assert "Implementation alone is not completion" in text
    assert "references/final-report-templates.md" in text
    assert "Submit / PR Preparation is mandatory" in text
    assert "choose the delivery path immediately" in text
    assert "final response MUST start with `## 1. Delivery Summary`" in text
    assert "Delivery Final Report" in text
    assert "Delivery Path" in text
    assert '"workflowPath": "lightweight | full | delivery"' in text
    assert "Delivery tasks MUST use Delivery Final Report" in text
    assert "Before creating a PR/MR, establish PR scope" in text
    assert "PR Scope Gate" in text
    assert "Only after this progress update" in text
    assert "same base/head pair" in text
    assert "Included commits, from `base..head`" in text
    assert "Do not write `checked` only" in text
    assert "do not synthesize remote commits" in text
    assert "different SHAs from local commits" in text
    assert "gh pr create" in text
    assert "target base branch" in text
    assert "opening a browser PR/MR page is not PR/MR creation" in text
    assert "missing dependency" in text
    assert "Informal summaries" in text
    assert templates_path.is_file()
    assert "Lightweight Final Report" in templates
    assert "Full Final Report" in templates
    assert "Delivery Final Report" in templates
    assert "Delivery-only final responses must start" in templates
    assert "Do not use Lightweight Final Report" in templates
    assert "Included commits must list commit hash and subject" in templates
    assert "## 2. PR Scope" in templates
    assert "- Base:" in templates
    assert "- Head:" in templates
    assert "- Included commits:" in templates
    assert "- Unrelated commits included:" in templates
    assert "- Files included:" in templates
    assert "- Files excluded:" in templates
    assert "Clarify Stop Template" in templates
    assert "Final Self-Check" in templates
    assert "## 1. Triage / Clarify" in templates
    assert "## 2. Module Location" in templates
    assert "## 3. Implementation Summary" in templates
    assert "## 4. Verification" in templates
    assert "## 5. Submit / PR Preparation" in templates


def test_sync_bundled_into_workspace_includes_coding_flow(tmp_path: Path):
    workdir = tmp_path / "workspace"
    workdir.mkdir()

    skills_loader.sync_bundled_into_workspace(workdir)

    copied = workdir / "skills" / "coding-flow" / "SKILL.md"
    assert copied.is_file()
    assert "Coding Flow" in copied.read_text(encoding="utf-8")
