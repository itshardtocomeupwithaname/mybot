from pathlib import Path

from mybot.tools import user_profile


def test_read_user_profile_creates_from_template(tmp_path: Path, monkeypatch):
    templates = tmp_path / "templates"
    templates.mkdir()
    (templates / "USER.md").write_text("# User\n\nName: test\n", encoding="utf-8")
    monkeypatch.setattr(user_profile, "TEMPLATES_DIR", templates)

    user_root = tmp_path / ".mybot"
    result = user_profile.run_read_user_profile(user_root)

    assert (user_root / "USER.md").read_text(encoding="utf-8") == "# User\n\nName: test\n"
    assert "User profile:" in result
    assert "1: # User" in result


def test_read_user_profile_returns_existing_content(tmp_path: Path):
    user_root = tmp_path / ".mybot"
    user_root.mkdir()
    (user_root / "USER.md").write_text("existing profile\n", encoding="utf-8")

    result = user_profile.run_read_user_profile(user_root, show_line_numbers=False)

    assert "existing profile" in result


def test_update_user_profile_creates_then_replaces_template(tmp_path: Path, monkeypatch):
    templates = tmp_path / "templates"
    templates.mkdir()
    (templates / "USER.md").write_text("Language: (optional)\n", encoding="utf-8")
    monkeypatch.setattr(user_profile, "TEMPLATES_DIR", templates)

    user_root = tmp_path / ".mybot"
    result = user_profile.run_update_user_profile(
        "Language: (optional)",
        "Language: 中文",
        user_root,
    )

    assert "Replaced 1 occurrence(s)" in result
    assert (user_root / "USER.md").read_text(encoding="utf-8") == "Language: 中文\n"


def test_update_user_profile_replaces_single_match(tmp_path: Path):
    user_root = tmp_path / ".mybot"
    user_root.mkdir()
    (user_root / "USER.md").write_text("Response length: detailed\n", encoding="utf-8")

    result = user_profile.run_update_user_profile(
        "Response length: detailed",
        "Response length: brief",
        user_root,
    )

    assert "Replaced 1 occurrence(s)" in result
    assert (user_root / "USER.md").read_text(encoding="utf-8") == "Response length: brief\n"


def test_update_user_profile_rejects_ambiguous_match(tmp_path: Path):
    user_root = tmp_path / ".mybot"
    user_root.mkdir()
    (user_root / "USER.md").write_text("same\nsame\n", encoding="utf-8")

    result = user_profile.run_update_user_profile("same", "changed", user_root)

    assert "Error: expected exactly 1 match" in result
    assert (user_root / "USER.md").read_text(encoding="utf-8") == "same\nsame\n"


def test_update_user_profile_rejects_expected_count_mismatch(tmp_path: Path):
    user_root = tmp_path / ".mybot"
    user_root.mkdir()
    (user_root / "USER.md").write_text("same\nsame\n", encoding="utf-8")

    result = user_profile.run_update_user_profile(
        "same",
        "changed",
        user_root,
        expected_count=1,
    )

    assert "Error: expected 1 matches, found 2" in result
    assert (user_root / "USER.md").read_text(encoding="utf-8") == "same\nsame\n"


def test_update_user_profile_can_replace_all(tmp_path: Path):
    user_root = tmp_path / ".mybot"
    user_root.mkdir()
    (user_root / "USER.md").write_text("same\nsame\n", encoding="utf-8")

    result = user_profile.run_update_user_profile(
        "same",
        "changed",
        user_root,
        replace_all=True,
    )

    assert "Replaced 2 occurrence(s)" in result
    assert (user_root / "USER.md").read_text(encoding="utf-8") == "changed\nchanged\n"
