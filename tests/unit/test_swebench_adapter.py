import json
import sys
from pathlib import Path

from mybot.eval.swebench.evaluate import (
    _apply_and_compare_source_files,
    _composite_verdict,
    _git_apply_patch,
    _reset_repo,
    compute_similarity,
    evaluate_patch_locally,
    is_test_file,
    normalize_diff,
    parse_modified_files,
)
from mybot.eval.swebench.harness import build_harness_command
from mybot.eval.swebench.loader import SwebenchInstance, load_instances_file
from mybot.eval.swebench.patch import modified_files_from_status
from mybot.eval.swebench.predictions import prediction_record, write_predictions_jsonl
from mybot.eval.swebench.runner import _retry_prompt, _validation_feedback, build_prompt
from mybot.eval.swebench.validation import infer_related_test_files, run_related_tests_feedback, validation_feedback
from mybot.eval.swebench.workspace import repo_url, safe_instance_dir_name, safe_repo_dir_name


def test_swebench_instance_from_record_uses_required_fields():
    instance = SwebenchInstance.from_record(
        {
            "instance_id": "django__django-12345",
            "repo": "django/django",
            "base_commit": "abc123",
            "problem_statement": "Fix the bug.",
            "patch": "gold patch content",
        }
    )

    assert instance.instance_id == "django__django-12345"
    assert instance.repo == "django/django"
    assert instance.base_commit == "abc123"
    assert instance.problem_statement == "Fix the bug."
    assert instance.patch == "gold patch content"
    assert instance.test_patch is None


def test_swebench_instance_from_record_includes_optional_fields():
    instance = SwebenchInstance.from_record(
        {
            "instance_id": "django__django-12345",
            "repo": "django/django",
            "base_commit": "abc123",
            "problem_statement": "Fix the bug.",
            "patch": "diff --git a/foo.py b/foo.py\n",
            "test_patch": "diff --git a/tests/test_foo.py b/tests/test_foo.py\n",
            "FAIL_TO_PASS": '["tests/test_foo.py::test_bar"]',
            "PASS_TO_PASS": '["tests/test_other.py::test_baz"]',
        }
    )
    assert instance.patch == "diff --git a/foo.py b/foo.py\n"
    assert instance.test_patch == "diff --git a/tests/test_foo.py b/tests/test_foo.py\n"
    assert instance.fail_to_pass == '["tests/test_foo.py::test_bar"]'
    assert instance.pass_to_pass == '["tests/test_other.py::test_baz"]'


def test_build_prompt_includes_issue_but_not_gold_patch_fields():
    instance = SwebenchInstance(
        instance_id="sympy__sympy-1",
        repo="sympy/sympy",
        base_commit="abc123",
        problem_statement="The simplifier returns the wrong result.",
    )

    prompt = build_prompt(instance)

    assert "The simplifier returns the wrong result." in prompt
    assert "instance_id: sympy__sympy-1" in prompt
    assert "repo: sympy/sympy" in prompt
    assert "base_commit: abc123" in prompt
    assert "Required workflow" in prompt
    assert "Do not modify tests" in prompt
    assert "minimal reproduction" in prompt
    assert "Run the reproduction" in prompt
    assert "test_foo.py" in prompt
    assert "existing project tests" in prompt
    assert "Final response format" in prompt
    assert "gold" not in prompt.lower()


def test_validation_feedback_extracts_failure_context(tmp_path):
    history = tmp_path / "history.md"
    history.write_text(
        "before\nFAILED tests/test_bug.py::test_bug - AssertionError\nE assert 3 == 1\nafter\n",
        encoding="utf-8",
    )

    feedback = _validation_feedback(
        {
            "final_answer": "Ran pytest and saw a failure.",
            "adapter_stdout": "",
            "adapter_stderr": "",
            "history_path": str(history),
        }
    )

    assert "FAILED tests/test_bug.py::test_bug" in feedback
    assert "E assert 3 == 1" in feedback


def test_validation_feedback_requires_related_existing_tests(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "src" / "flask").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "src" / "flask" / "config.py").write_text("value = 1\n", encoding="utf-8")
    (repo / "tests" / "test_config.py").write_text("def test_config(): pass\n", encoding="utf-8")
    _run_git(repo, "init")
    _run_git(repo, "config", "user.email", "test@example.com")
    _run_git(repo, "config", "user.name", "Test")
    _run_git(repo, "add", ".")
    _run_git(repo, "commit", "-m", "init")
    (repo / "src" / "flask" / "config.py").write_text("value = 2\n", encoding="utf-8")

    feedback = validation_feedback(
        {
            "final_answer": "Ran a reproduction script and it passed.",
            "adapter_stdout": "",
            "adapter_stderr": "",
        },
        repo_dir=repo,
    )

    assert "VALIDATION INCOMPLETE" in feedback
    assert "src/flask/config.py" in feedback
    assert "tests/test_config.py" in feedback


def test_validation_feedback_accepts_mentioned_related_existing_tests(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "xarray" / "core").mkdir(parents=True)
    (repo / "xarray" / "tests").mkdir(parents=True)
    (repo / "xarray" / "core" / "variable.py").write_text("value = 1\n", encoding="utf-8")
    (repo / "xarray" / "tests" / "test_variable.py").write_text("def test_variable(): pass\n", encoding="utf-8")
    _run_git(repo, "init")
    _run_git(repo, "config", "user.email", "test@example.com")
    _run_git(repo, "config", "user.name", "Test")
    _run_git(repo, "add", ".")
    _run_git(repo, "commit", "-m", "init")
    (repo / "xarray" / "core" / "variable.py").write_text("value = 2\n", encoding="utf-8")

    feedback = validation_feedback(
        {
            "final_answer": "Existing project tests run: python -m pytest xarray/tests/test_variable.py -q passed.",
            "adapter_stdout": "",
            "adapter_stderr": "",
        },
        repo_dir=repo,
    )

    assert "VALIDATION INCOMPLETE" not in feedback


def test_validation_feedback_rejects_failed_related_existing_tests(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "src" / "flask").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "src" / "flask" / "config.py").write_text("value = 1\n", encoding="utf-8")
    (repo / "tests" / "test_config.py").write_text("def test_config(): pass\n", encoding="utf-8")
    _run_git(repo, "init")
    _run_git(repo, "config", "user.email", "test@example.com")
    _run_git(repo, "config", "user.name", "Test")
    _run_git(repo, "add", ".")
    _run_git(repo, "commit", "-m", "init")
    (repo / "src" / "flask" / "config.py").write_text("value = 2\n", encoding="utf-8")

    feedback = validation_feedback(
        {
            "final_answer": "Existing project tests run:\n- python -m pytest tests/test_config.py -q: failed due to environment issue; AttributeError from pytest.",
            "adapter_stdout": "",
            "adapter_stderr": "",
        },
        repo_dir=repo,
    )

    assert "VALIDATION FAILED" in feedback
    assert "tests/test_config.py" in feedback


def test_infer_related_test_files_matches_source_stem(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "package").mkdir()
    (repo / "tests").mkdir()
    (repo / "package" / "parser.py").write_text("", encoding="utf-8")
    (repo / "tests" / "test_parser.py").write_text("", encoding="utf-8")
    (repo / "tests" / "test_other.py").write_text("", encoding="utf-8")

    assert infer_related_test_files(repo, [Path("package/parser.py")]) == [Path("tests/test_parser.py")]


def test_run_related_tests_feedback_reports_pytest_failure(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "package").mkdir()
    (repo / "tests").mkdir()
    (repo / "package" / "parser.py").write_text("value = 1\n", encoding="utf-8")
    (repo / "tests" / "test_parser.py").write_text(
        "def test_parser():\n    assert False, 'adapter saw failure'\n",
        encoding="utf-8",
    )
    _run_git(repo, "init")
    _run_git(repo, "config", "user.email", "test@example.com")
    _run_git(repo, "config", "user.name", "Test")
    _run_git(repo, "add", ".")
    _run_git(repo, "commit", "-m", "init")
    (repo / "package" / "parser.py").write_text("value = 2\n", encoding="utf-8")

    feedback = run_related_tests_feedback(repo, timeout=30)

    assert "RELATED TESTS FAILED" in feedback
    assert "tests/test_parser.py" in feedback
    assert "adapter saw failure" in feedback


def test_run_related_tests_feedback_is_empty_when_pytest_passes(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "package").mkdir()
    (repo / "tests").mkdir()
    (repo / "package" / "parser.py").write_text("value = 1\n", encoding="utf-8")
    (repo / "tests" / "test_parser.py").write_text("def test_parser():\n    assert True\n", encoding="utf-8")
    _run_git(repo, "init")
    _run_git(repo, "config", "user.email", "test@example.com")
    _run_git(repo, "config", "user.name", "Test")
    _run_git(repo, "add", ".")
    _run_git(repo, "commit", "-m", "init")
    (repo / "package" / "parser.py").write_text("value = 2\n", encoding="utf-8")

    assert run_related_tests_feedback(repo, timeout=30) == ""


def test_retry_prompt_includes_previous_failure():
    prompt = _retry_prompt("Base prompt", attempt=2, feedback="FAILED test_bug")

    assert "Base prompt" in prompt
    assert "Previous Attempt Feedback" in prompt
    assert "FAILED test_bug" in prompt
    assert "CRITICAL REQUIREMENTS" in prompt
    assert "project tests" in prompt
    assert "newly added tests" in prompt
    assert "test_foo.py" in prompt
    assert "Do not list unrun tests as validation" in prompt


def test_modified_files_from_status_handles_renames_and_regular_changes():
    status = " M package/module.py\nA  new_file.py\nR  old.py -> new.py\n?? scratch.txt\n"

    assert modified_files_from_status(status) == [
        "package/module.py",
        "new_file.py",
        "new.py",
        "scratch.txt",
    ]


def test_workspace_helpers_format_safe_paths_and_urls():
    assert safe_instance_dir_name("django/django#123") == "django_django_123"
    assert safe_repo_dir_name("django/django") == "django__django"
    assert repo_url("django/django") == "https://github.com/django/django.git"


def test_write_predictions_jsonl(tmp_path):
    records = [
        prediction_record(
            instance_id="django__django-12345",
            model_name="mybot-gpt",
            patch_text="diff --git a/a.py b/a.py\n",
        )
    ]

    path = tmp_path / "predictions.jsonl"
    write_predictions_jsonl(records, path)

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0]) == {
        "instance_id": "django__django-12345",
        "model_name_or_path": "mybot-gpt",
        "model_patch": "diff --git a/a.py b/a.py\n",
    }


def test_load_instances_file_supports_jsonl_and_filters(tmp_path):
    path = tmp_path / "instances.jsonl"
    path.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "instance_id": "one",
                        "repo": "owner/one",
                        "base_commit": "abc",
                        "problem_statement": "Fix one.",
                    }
                ),
                json.dumps(
                    {
                        "instance_id": "two",
                        "repo": "owner/two",
                        "base_commit": "def",
                        "problem_statement": "Fix two.",
                    }
                ),
            ]
        ),
        encoding="utf-8",
    )

    instances = load_instances_file(path, instance_id="two")

    assert len(instances) == 1
    assert instances[0].instance_id == "two"
    assert instances[0].repo == "owner/two"


def test_build_harness_command():
    command = build_harness_command(
        predictions_path="predictions.jsonl",
        dataset="princeton-nlp/SWE-bench_Lite",
        split="test",
        run_id="mybot-run",
        max_workers=2,
    )

    assert command == [
        sys.executable,
        "-m",
        "swebench.harness.run_evaluation",
        "--dataset_name",
        "princeton-nlp/SWE-bench_Lite",
        "--split",
        "test",
        "--predictions_path",
        "predictions.jsonl",
        "--max_workers",
        "2",
        "--run_id",
        "mybot-run",
    ]


# --- Local evaluation tests ---


def test_parse_modified_files_extracts_file_paths():
    patch = "diff --git a/src/module.py b/src/module.py\n--- a/src/module.py\n+++ b/src/module.py\n@@ -1 +1 @@\n-old\n+new\n"
    assert parse_modified_files(patch) == {"src/module.py"}


def test_parse_modified_files_handles_multiple_files():
    patch = (
        "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-old\n+new\n"
        "diff --git a/b.py b/b.py\n--- a/b.py\n+++ b/b.py\n@@ -1 +1 @@\n-old\n+new\n"
    )
    assert parse_modified_files(patch) == {"a.py", "b.py"}


def test_parse_modified_files_empty_patch():
    assert parse_modified_files("") == set()


def test_is_test_file_detects_test_files():
    assert is_test_file("tests/test_foo.py")
    assert is_test_file("xarray/tests/test_variable.py")
    assert is_test_file("src/foo/test_bar.py")
    assert not is_test_file("src/module.py")
    assert not is_test_file("package/foo/bar.py")


def test_normalize_diff_strips_line_numbers():
    raw = "@@ -10,4 +12,3 @@ some context\n+new line\n-old line\n"
    normalized = normalize_diff(raw)
    assert "@@ ... @@" in normalized
    assert "+new line" in normalized
    assert "-old line" in normalized
    assert "10,4" not in normalized
    assert "12,3" not in normalized


def test_compute_similarity_identical():
    assert compute_similarity("hello", "hello") == 1.0


def test_compute_similarity_completely_different():
    assert compute_similarity("abc", "xyz") == 0.0


def test_compute_similarity_both_empty():
    assert compute_similarity("", "") == 1.0


def test_compute_similarity_one_empty():
    assert compute_similarity("abc", "") == 0.0


def test__composite_verdict_source_match():
    status, _ = _composite_verdict(
        files_match=True, diff_similarity=1.0, source_match=True,
        missing_files=[], extra_files=[],
    )
    assert status == "resolved"


def test__composite_verdict_high_similarity():
    status, _ = _composite_verdict(
        files_match=True, diff_similarity=0.85, source_match=None,
        missing_files=[], extra_files=[],
    )
    assert status == "likely_resolved"


def test__composite_verdict_source_mismatch():
    status, _ = _composite_verdict(
        files_match=True, diff_similarity=0.3, source_match=False,
        missing_files=[], extra_files=[],
    )
    assert status == "unresolved"


def test__composite_verdict_high_source_similarity():
    status, _ = _composite_verdict(
        files_match=True, diff_similarity=0.3, source_match=False,
        missing_files=[], extra_files=[],
        source_file_similarities={"src/mod.py": 0.998},
    )
    assert status == "likely_resolved"


def test__composite_verdict_missing_files():
    status, _ = _composite_verdict(
        files_match=False, diff_similarity=0.0, source_match=None,
        missing_files=["src/foo.py"], extra_files=[],
    )
    assert status == "unresolved"


def test__composite_verdict_extra_files():
    status, _ = _composite_verdict(
        files_match=False, diff_similarity=0.0, source_match=None,
        missing_files=[], extra_files=["src/bar.py"],
    )
    assert status == "unresolved"


def test_evaluate_patch_locally_no_gold_patch():
    instance = SwebenchInstance(
        instance_id="test/task", repo="test/repo",
        base_commit="abc", problem_statement="Fix bug.",
    )
    result = evaluate_patch_locally(instance, Path("/fake"), "diff --git a/a.py b/a.py\n")
    assert result["status"] == "no_gold_patch"


def test_evaluate_patch_locally_with_gold_patch(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "src").mkdir()
    (repo / "src" / "module.py").write_text("# original\nvalue = 1\n", encoding="utf-8")
    _run_git(repo, "init")
    _run_git(repo, "config", "user.email", "test@example.com")
    _run_git(repo, "config", "user.name", "Test")
    _run_git(repo, "add", ".")
    _run_git(repo, "commit", "-m", "init")

    gold = "diff --git a/src/module.py b/src/module.py\n--- a/src/module.py\n+++ b/src/module.py\n@@ -1,2 +1,2 @@\n # original\n-value = 1\n+value = 2\n"
    generated = gold  # same patch

    instance = SwebenchInstance(
        instance_id="test/task", repo="test/repo",
        base_commit="HEAD", problem_statement="Fix bug.",
        patch=gold,
    )
    result = evaluate_patch_locally(instance, repo, generated)

    assert result["status"] == "resolved"
    assert result["file_match"]["files_match"] is True
    assert result["diff_similarity"]["score"] > 0.9


def test_evaluate_patch_locally_generated_differs(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "src").mkdir()
    (repo / "src" / "module.py").write_text("# original\nvalue = 1\n", encoding="utf-8")
    _run_git(repo, "init")
    _run_git(repo, "config", "user.email", "test@example.com")
    _run_git(repo, "config", "user.name", "Test")
    _run_git(repo, "add", ".")
    _run_git(repo, "commit", "-m", "init")

    gold = "diff --git a/src/module.py b/src/module.py\n--- a/src/module.py\n+++ b/src/module.py\n@@ -1,2 +1,2 @@\n # original\n-value = 1\n+value = 2\n"
    generated = "diff --git a/src/module.py b/src/module.py\n--- a/src/module.py\n+++ b/src/module.py\n@@ -1,2 +1,2 @@\n # original\n-value = 1\n+value = 999\n"

    instance = SwebenchInstance(
        instance_id="test/task", repo="test/repo",
        base_commit="HEAD", problem_statement="Fix bug.",
        patch=gold,
    )
    result = evaluate_patch_locally(instance, repo, generated)

    assert result["status"] == "unresolved"


def test__reset_repo_clears_changes(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "f.txt").write_text("original\n", encoding="utf-8")
    _run_git(repo, "init")
    _run_git(repo, "config", "user.email", "test@example.com")
    _run_git(repo, "config", "user.name", "Test")
    _run_git(repo, "add", ".")
    _run_git(repo, "commit", "-m", "init")
    (repo / "f.txt").write_text("modified\n", encoding="utf-8")

    _reset_repo(repo)
    assert repo.joinpath("f.txt").read_text(encoding="utf-8") == "original\n"


def test__git_apply_patch_applies_correctly(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "f.txt").write_text("old\n", encoding="utf-8")
    _run_git(repo, "init")
    _run_git(repo, "config", "user.email", "test@example.com")
    _run_git(repo, "config", "user.name", "Test")
    _run_git(repo, "add", ".")
    _run_git(repo, "commit", "-m", "init")

    patch = "diff --git a/f.txt b/f.txt\n--- a/f.txt\n+++ b/f.txt\n@@ -1 +1 @@\n-old\n+new\n"
    assert _git_apply_patch(repo, patch) is True
    assert repo.joinpath("f.txt").read_text(encoding="utf-8") == "new\n"


def test__git_apply_patch_fails_on_empty():
    assert _git_apply_patch(Path("."), "") is False


def test__apply_and_compare_source_files_matches(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "f.txt").write_text("base\n", encoding="utf-8")
    _run_git(repo, "init")
    _run_git(repo, "config", "user.email", "test@example.com")
    _run_git(repo, "config", "user.name", "Test")
    _run_git(repo, "add", ".")
    _run_git(repo, "commit", "-m", "init")

    gold = "diff --git a/f.txt b/f.txt\n--- a/f.txt\n+++ b/f.txt\n@@ -1 +1 @@\n-base\n+gold\n"
    gen = "diff --git a/f.txt b/f.txt\n--- a/f.txt\n+++ b/f.txt\n@@ -1 +1 @@\n-base\n+gold\n"

    result = _apply_and_compare_source_files(repo, gold, gen, {"f.txt"})
    assert result["all_match"] is True
    assert result["any_compared"] is True
    assert result["file_comparisons"]["f.txt"]["match"] is True
    assert result["file_comparisons"]["f.txt"]["similarity"] == 1.0


def test__apply_and_compare_source_files_differs(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "f.txt").write_text("base\n", encoding="utf-8")
    _run_git(repo, "init")
    _run_git(repo, "config", "user.email", "test@example.com")
    _run_git(repo, "config", "user.name", "Test")
    _run_git(repo, "add", ".")
    _run_git(repo, "commit", "-m", "init")

    gold = "diff --git a/f.txt b/f.txt\n--- a/f.txt\n+++ b/f.txt\n@@ -1 +1 @@\n-base\n+gold\n"
    gen = "diff --git a/f.txt b/f.txt\n--- a/f.txt\n+++ b/f.txt\n@@ -1 +1 @@\n-base\n+different\n"

    result = _apply_and_compare_source_files(repo, gold, gen, {"f.txt"})
    assert result["all_match"] is False
    assert result["file_comparisons"]["f.txt"]["match"] is False


def test_parse_modified_files_ignores_dev_null():
    patch = (
        "diff --git a/src/old.py b/src/old.py\n"
        "deleted file mode 100644\n"
        "--- a/src/old.py\n"
        "+++ /dev/null\n"
        "diff --git a/src/new.py b/src/new.py\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        "+++ b/src/new.py\n"
    )
    files = parse_modified_files(patch)
    assert "src/old.py" in files
    assert "src/new.py" in files


def _run_git(repo, *args):
    import subprocess

    subprocess.run(["git", *args], cwd=repo, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
