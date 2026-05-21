import json
from pathlib import Path

from mybot.tools.filesystem import run_read, run_replace_in_file, run_write
from mybot.tools.patch import run_apply_patch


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
    assert "More: 1 additional lines not shown. Use offset=4 to continue." in result


def test_run_read_marks_end_of_file(tmp_workdir: Path):
    run_write("notes/test.txt", "a\nb", tmp_workdir)

    result = run_read("notes/test.txt", tmp_workdir)

    assert "Lines: 1-2 of 2" in result
    assert "End of file - total 2 lines" in result


def test_run_read_rejects_offset_beyond_end(tmp_workdir: Path):
    run_write("notes/test.txt", "a\nb", tmp_workdir)

    result = run_read("notes/test.txt", tmp_workdir, offset=5)

    assert result == "Error: offset 5 is beyond end of file (2 lines)"


def test_run_read_outside_workdir_requires_approval(tmp_workdir: Path, tmp_path: Path):
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")

    result = run_read(str(outside), tmp_workdir)
    payload = json.loads(result)

    assert payload["kind"] == "file_read.authorization_required"
    assert payload["path"] == str(outside)
    assert payload["workdir"] == str(tmp_workdir)


def test_run_read_outside_workdir_with_approval_override(tmp_workdir: Path, tmp_path: Path):
    outside = tmp_path / "outside.txt"
    outside.write_text("line1\nline2", encoding="utf-8")

    result = run_read(str(outside), tmp_workdir, approval_override=True)

    assert f"File: {outside}" in result
    assert "1: line1" in result
    assert "2: line2" in result


def test_run_read_relative_escape_with_approval_resolves_from_workdir(tmp_workdir: Path, tmp_path: Path):
    outside = tmp_workdir.parent / "outside.txt"
    outside.write_text("outside", encoding="utf-8")

    result = run_read("../outside.txt", tmp_workdir, approval_override=True)

    assert "File: ../outside.txt" in result
    assert "1: outside" in result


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


def test_run_apply_patch_adds_file(tmp_workdir: Path):
    result = run_apply_patch(
        """*** Begin Patch
*** Add File: notes/new.txt
+hello
+world
*** End Patch""",
        tmp_workdir,
    )

    assert result == "Applied patch:\n- added notes/new.txt"
    assert (tmp_workdir / "notes" / "new.txt").read_text(encoding="utf-8") == "hello\nworld\n"


def test_run_apply_patch_updates_file(tmp_workdir: Path):
    run_write("app.py", "def greet():\n    return 'hi'\n", tmp_workdir)

    result = run_apply_patch(
        """*** Begin Patch
*** Update File: app.py
@@
 def greet():
-    return 'hi'
+    return 'hello'
*** End Patch""",
        tmp_workdir,
    )

    assert result == "Applied patch:\n- updated app.py"
    assert (tmp_workdir / "app.py").read_text(encoding="utf-8") == "def greet():\n    return 'hello'\n"


def test_run_apply_patch_rejects_workspace_escape(tmp_workdir: Path):
    result = run_apply_patch(
        """*** Begin Patch
*** Add File: ../escape.txt
+bad
*** End Patch""",
        tmp_workdir,
    )

    assert result == "Error: Path escapes workspace: ../escape.txt"


def test_run_apply_patch_reports_missing_context(tmp_workdir: Path):
    run_write("app.py", "print('ok')\n", tmp_workdir)

    result = run_apply_patch(
        """*** Begin Patch
*** Update File: app.py
@@
-print('missing')
+print('fixed')
*** End Patch""",
        tmp_workdir,
    )

    assert result == "Error: Hunk context not found in app.py"
