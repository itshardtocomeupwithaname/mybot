from pathlib import Path

from mybot.tools.filesystem import run_edit, run_read, run_write


def test_run_write_and_read_round_trip(tmp_workdir: Path):
    write_result = run_write("notes/test.txt", "line1\nline2\nline3", tmp_workdir)

    assert write_result == "Wrote 17 bytes"
    assert run_read("notes/test.txt", tmp_workdir) == "line1\nline2\nline3"


def test_run_read_respects_limit(tmp_workdir: Path):
    run_write("notes/test.txt", "a\nb\nc", tmp_workdir)

    result = run_read("notes/test.txt", tmp_workdir, limit=2)

    assert result == "a\nb\n... (1 more)"


def test_run_edit_replaces_first_match_only(tmp_workdir: Path):
    run_write("edit.txt", "foo bar foo", tmp_workdir)

    result = run_edit("edit.txt", "foo", "baz", tmp_workdir)

    assert result == "Edited edit.txt"
    assert run_read("edit.txt", tmp_workdir) == "baz bar foo"


def test_run_edit_returns_error_when_text_missing(tmp_workdir: Path):
    run_write("edit.txt", "foo bar", tmp_workdir)

    result = run_edit("edit.txt", "missing", "baz", tmp_workdir)

    assert result == "Error: Text not found in edit.txt"
