from mybot.tools.search import run_glob, run_grep


def test_run_glob_returns_matches_and_no_matches(tmp_workdir):
    (tmp_workdir / "src").mkdir()
    (tmp_workdir / "src" / "a.py").write_text("print('a')", encoding="utf-8")
    (tmp_workdir / "src" / "nested").mkdir()
    (tmp_workdir / "src" / "nested" / "b.py").write_text("print('b')", encoding="utf-8")

    result = run_glob("src/**/*.py", tmp_workdir)

    assert "src/a.py" in result or "src\\a.py" in result
    assert "src/nested/b.py" in result or "src\\nested\\b.py" in result
    assert run_glob("src/**/*.md", tmp_workdir) == "No matches."


def test_run_glob_supports_path_and_result_limit(tmp_workdir):
    (tmp_workdir / "src").mkdir()
    (tmp_workdir / "src" / "a.py").write_text("print('a')", encoding="utf-8")
    (tmp_workdir / "src" / "b.py").write_text("print('b')", encoding="utf-8")

    result = run_glob("*.py", tmp_workdir, path="src", max_results=1)

    assert ".py" in result
    assert "... (1 more)" in result


def test_run_grep_supports_context_and_filter(tmp_workdir):
    (tmp_workdir / "src").mkdir()
    (tmp_workdir / "src" / "a.py").write_text("one\ntarget\nthree\n", encoding="utf-8")
    (tmp_workdir / "src" / "a.txt").write_text("target\n", encoding="utf-8")

    result = run_grep("target", tmp_workdir, include="*.py", context=1)

    assert "src\\a.py:1:" in result or "src/a.py:1:" in result
    assert ">>> target" in result
    assert "a.txt" not in result


def test_run_grep_supports_exclude_case_and_max_matches(tmp_workdir):
    (tmp_workdir / "src").mkdir()
    (tmp_workdir / "src" / "a.py").write_text("Target\nTarget\n", encoding="utf-8")
    (tmp_workdir / "src" / "b.py").write_text("target\n", encoding="utf-8")

    result = run_grep(
        "target",
        tmp_workdir,
        path="src",
        include="*.py",
        exclude="b.py",
        case_sensitive=False,
        max_matches=1,
    )

    assert "src/a.py:1:" in result or "src\\a.py:1:" in result
    assert "b.py" not in result
    assert "stopped after 1 matches" in result


def test_run_grep_rejects_invalid_regex(tmp_workdir):
    assert run_grep("(", tmp_workdir) .startswith("Error: invalid regex")
