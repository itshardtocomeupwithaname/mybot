from pathlib import Path

from mybot.app import steering_sync


def test_sync_steering_templates_copies_missing_without_overwriting(tmp_path: Path, monkeypatch):
    templates = tmp_path / "templates"
    templates.mkdir()
    for name in steering_sync.STEERING_FILENAMES:
        (templates / name).write_text(f"template {name}", encoding="utf-8")
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    (workdir / "USER.md").write_text("custom user", encoding="utf-8")
    monkeypatch.setattr(steering_sync, "TEMPLATES_DIR", templates)

    steering_sync.sync_steering_templates(workdir)

    assert (workdir / "SOUL.md").read_text(encoding="utf-8") == "template SOUL.md"
    assert (workdir / "USER.md").read_text(encoding="utf-8") == "custom user"


def test_read_steering_file_prefers_workdir_and_falls_back_to_template(tmp_path: Path, monkeypatch):
    templates = tmp_path / "templates"
    templates.mkdir()
    (templates / "SOUL.md").write_text("fallback", encoding="utf-8")
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    monkeypatch.setattr(steering_sync, "TEMPLATES_DIR", templates)

    assert steering_sync.read_steering_file(workdir, "SOUL.md") == "fallback"
    (workdir / "SOUL.md").write_text("local", encoding="utf-8")
    assert steering_sync.read_steering_file(workdir, "SOUL.md") == "local"
