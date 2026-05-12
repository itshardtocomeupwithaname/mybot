from pathlib import Path

from mybot.app import config
from mybot.app import skills_loader
from mybot.tools.skills import run_list_skills, run_read_skill


def test_list_skills_returns_empty_skills_when_none(monkeypatch, tmp_path: Path, tmp_workdir: Path):
    monkeypatch.setattr(config, "user_skills_dir", lambda: tmp_path / "missing")

    result = run_list_skills(tmp_workdir)

    assert result == "<skills></skills>"


def test_list_skills_returns_user_skill(monkeypatch, tmp_path: Path, tmp_workdir: Path):
    user_root = tmp_path / "user-skills"
    skill = user_root / "demo"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\ndescription: User demo\n---\n\nBody\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "user_skills_dir", lambda: user_root)

    result = run_list_skills(tmp_workdir)

    assert '<skill source="user" available="true">' in result
    assert "<name>demo</name>" in result
    assert "<description>User demo</description>" in result
    assert "<read_with>read_skill</read_with>" in result


def test_list_skills_prefers_workspace_skill(monkeypatch, tmp_path: Path, tmp_workdir: Path):
    user_root = tmp_path / "user-skills"
    user_skill = user_root / "demo"
    user_skill.mkdir(parents=True)
    (user_skill / "SKILL.md").write_text("User demo\n", encoding="utf-8")
    workspace_skill = tmp_workdir / "skills" / "demo"
    workspace_skill.mkdir(parents=True)
    (workspace_skill / "SKILL.md").write_text("Workspace demo\n", encoding="utf-8")
    monkeypatch.setattr(config, "user_skills_dir", lambda: user_root)

    result = run_list_skills(tmp_workdir)

    assert '<skill source="workspace" available="true">' in result
    assert "Workspace demo" in result
    assert "User demo" not in result


def test_list_skills_reflects_newly_added_skill(monkeypatch, tmp_path: Path, tmp_workdir: Path):
    user_root = tmp_path / "user-skills"
    monkeypatch.setattr(config, "user_skills_dir", lambda: user_root)

    assert run_list_skills(tmp_workdir) == "<skills></skills>"
    skill = user_root / "demo"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("Dynamic demo\n", encoding="utf-8")

    result = run_list_skills(tmp_workdir)

    assert "<name>demo</name>" in result
    assert "Dynamic demo" in result


def test_read_skill_reads_user_skill(monkeypatch, tmp_path: Path, tmp_workdir: Path):
    user_root = tmp_path / "user-skills"
    skill = user_root / "demo"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("User skill\n", encoding="utf-8")
    monkeypatch.setattr(config, "user_skills_dir", lambda: user_root)

    result = run_read_skill("demo", tmp_workdir)

    assert "Skill: demo" in result
    assert "Source: user" in result
    assert "1: User skill" in result


def test_read_skill_prefers_workspace_skill(monkeypatch, tmp_path: Path, tmp_workdir: Path):
    user_root = tmp_path / "user-skills"
    user_skill = user_root / "demo"
    user_skill.mkdir(parents=True)
    (user_skill / "SKILL.md").write_text("User skill\n", encoding="utf-8")
    workspace_skill = tmp_workdir / "skills" / "demo"
    workspace_skill.mkdir(parents=True)
    (workspace_skill / "SKILL.md").write_text("Workspace skill\n", encoding="utf-8")
    monkeypatch.setattr(config, "user_skills_dir", lambda: user_root)

    result = run_read_skill("demo", tmp_workdir)

    assert "Source: workspace" in result
    assert "Workspace skill" in result
    assert "User skill" not in result


def test_read_skill_reads_resource(monkeypatch, tmp_path: Path, tmp_workdir: Path):
    user_root = tmp_path / "user-skills"
    skill = user_root / "demo" / "references"
    skill.mkdir(parents=True)
    (user_root / "demo" / "SKILL.md").write_text("Main\n", encoding="utf-8")
    (skill / "guide.md").write_text("Guide\n", encoding="utf-8")
    monkeypatch.setattr(config, "user_skills_dir", lambda: user_root)

    result = run_read_skill("demo", tmp_workdir, resource="references/guide.md", show_line_numbers=False)

    assert "Resource: references/guide.md" in result
    assert "Guide" in result


def test_read_skill_rejects_unknown_skill(monkeypatch, tmp_path: Path, tmp_workdir: Path):
    monkeypatch.setattr(config, "user_skills_dir", lambda: tmp_path / "missing")

    result = run_read_skill("missing", tmp_workdir)

    assert result == "Error: Skill not found: missing"


def test_read_skill_rejects_absolute_resource(monkeypatch, tmp_path: Path, tmp_workdir: Path):
    user_root = tmp_path / "user-skills"
    skill = user_root / "demo"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("Main\n", encoding="utf-8")
    monkeypatch.setattr(config, "user_skills_dir", lambda: user_root)

    result = run_read_skill("demo", tmp_workdir, resource=str((tmp_path / "secret.txt").resolve()))

    assert "Error: Skill resource must be relative" in result


def test_read_skill_rejects_resource_escape(monkeypatch, tmp_path: Path, tmp_workdir: Path):
    user_root = tmp_path / "user-skills"
    skill = user_root / "demo"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("Main\n", encoding="utf-8")
    monkeypatch.setattr(config, "user_skills_dir", lambda: user_root)

    result = run_read_skill("demo", tmp_workdir, resource="../secret.txt")

    assert "Error: Skill resource escapes skill directory" in result


def test_read_skill_rejects_directory(monkeypatch, tmp_path: Path, tmp_workdir: Path):
    user_root = tmp_path / "user-skills"
    skill = user_root / "demo"
    (skill / "references").mkdir(parents=True)
    (skill / "SKILL.md").write_text("Main\n", encoding="utf-8")
    monkeypatch.setattr(config, "user_skills_dir", lambda: user_root)

    result = run_read_skill("demo", tmp_workdir, resource="references")

    assert result == "Error: Skill resource is not a file: references"


def test_read_skill_supports_line_window(monkeypatch, tmp_path: Path, tmp_workdir: Path):
    user_root = tmp_path / "user-skills"
    skill = user_root / "demo"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("one\ntwo\nthree\n", encoding="utf-8")
    monkeypatch.setattr(config, "user_skills_dir", lambda: user_root)

    result = run_read_skill("demo", tmp_workdir, offset=2, limit=1)

    assert "Lines: 2-2 of 3" in result
    assert "2: two" in result
    assert "1: one" not in result
