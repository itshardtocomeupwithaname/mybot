from pathlib import Path

from mybot.app import steering_sync


def test_sync_steering_templates_copies_missing_without_overwriting(tmp_path: Path, monkeypatch):
    templates = tmp_path / "templates"
    templates.mkdir()
    for name in steering_sync.GLOBAL_USER_FILENAMES:
        (templates / name).write_text(f"template {name}", encoding="utf-8")
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    user_root = tmp_path / ".mybot"
    user_root.mkdir()
    (user_root / "USER.md").write_text("custom user", encoding="utf-8")
    monkeypatch.setattr(steering_sync, "TEMPLATES_DIR", templates)

    steering_sync.sync_steering_templates(workdir, user_root)

    assert not (workdir / "AGENTS.md").exists()
    assert (user_root / "USER.md").read_text(encoding="utf-8") == "custom user"


def test_read_steering_file_prefers_root_and_falls_back_to_template(tmp_path: Path, monkeypatch):
    templates = tmp_path / "templates"
    templates.mkdir()
    (templates / "AGENTS.md").write_text("fallback", encoding="utf-8")
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setattr(steering_sync, "TEMPLATES_DIR", templates)

    assert steering_sync.read_steering_file(root, "AGENTS.md") == "fallback"
    (root / "AGENTS.md").write_text("local", encoding="utf-8")
    assert steering_sync.read_steering_file(root, "AGENTS.md") == "local"
