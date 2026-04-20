from pathlib import Path

from mybot.tools.filesystem import run_read, run_replace_in_file, run_write


def test_run_write_and_read_round_trip(tmp_workdir: Path):
    write_result = run_write("notes/test.txt", "line1\nline2\nline3", tmp_workdir)

    assert write_result == "Wrote 17 bytes to notes/test.txt"
    result = run_read("notes/test.txt", tmp_workdir, show_line_numbers=False)
    assert "File: notes/test.txt" in result
    assert "line1\nline2\nline3" in result


def test_run_read_supports_offset_limit_and_line_numbers(tmp_workdir: Path):
    run_write("notes/test.txt", "a\nb\nc\nd", tmp_workdir)

    result = run_read("notes/test.txt", tmp_workdir, offset=2, limit=2)

    assert "Lines: 2-3 of 4" in result
    assert "2: b" in result
    assert "3: c" in result
    assert "More: 1 additional lines not shown" in result


def test_run_read_rejects_offset_beyond_end(tmp_workdir: Path):
    run_write("notes/test.txt", "a\nb", tmp_workdir)

    result = run_read("notes/test.txt", tmp_workdir, offset=5)

    assert result == "Error: offset 5 is beyond end of file (2 lines)"


def test_run_replace_in_file_requires_single_match_by_default(tmp_workdir: Path):
    run_write("edit.txt", "foo bar foo", tmp_workdir)

    result = run_replace_in_file("edit.txt", "foo", "baz", tmp_workdir)

    assert result == (
        "Error: expected exactly 1 match in edit.txt, found 2. "
        "Use expected_count or replace_all to make the intent explicit."
    )


def test_run_replace_in_file_replaces_single_match(tmp_workdir: Path):
    run_write("edit.txt", "foo bar", tmp_workdir)

    result = run_replace_in_file("edit.txt", "foo", "baz", tmp_workdir)

    assert result == "Replaced 1 occurrence(s) in edit.txt (matched 1 occurrence(s))"
    assert "baz bar" in run_read("edit.txt", tmp_workdir, show_line_numbers=False)


def test_run_replace_in_file_honors_expected_count(tmp_workdir: Path):
    run_write("edit.txt", "foo bar foo", tmp_workdir)

    result = run_replace_in_file("edit.txt", "foo", "baz", tmp_workdir, expected_count=2)

    assert result == "Replaced 1 occurrence(s) in edit.txt (matched 2 occurrence(s))"
    assert "baz bar foo" in run_read("edit.txt", tmp_workdir, show_line_numbers=False)


def test_run_replace_in_file_can_replace_all(tmp_workdir: Path):
    run_write("edit.txt", "foo bar foo", tmp_workdir)

    result = run_replace_in_file("edit.txt", "foo", "baz", tmp_workdir, replace_all=True)

    assert result == "Replaced 2 occurrence(s) in edit.txt (matched 2 occurrence(s))"
    assert "baz bar baz" in run_read("edit.txt", tmp_workdir, show_line_numbers=False)


def test_run_replace_in_file_returns_error_when_text_missing(tmp_workdir: Path):
    run_write("edit.txt", "foo bar", tmp_workdir)

    result = run_replace_in_file("edit.txt", "missing", "baz", tmp_workdir)

    assert result == "Error: Text not found in edit.txt"
