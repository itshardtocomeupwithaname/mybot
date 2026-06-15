# SWE-bench Adapter

`mybot.eval.swebench` is a lightweight SWE-bench patch generator. It reads SWE-bench instances, checks out the target repository at `base_commit`, runs `mybot run-task` in that repository, and writes a `patch.diff` plus a structured report.

This first version does not run the official SWE-bench Docker harness. Its `resolved` field is intentionally `null` and `evaluation` is `not_run`.

## Install Optional Dependency

```bash
pip install -e ".[swebench]"
```

For official harness evaluation, install the heavier harness extra in a Linux / WSL2 / Docker-ready environment:

```bash
pip install -e ".[swebench-harness]"
```

## Run One Instance

```bash
python -m mybot.eval.swebench --instance-id django__django-xxxxx --dataset princeton-nlp/SWE-bench_Lite --max-requests 80
```

Use `--config` if you do not use the default mybot config path:

```bash
python -m mybot.eval.swebench --instance-id django__django-xxxxx --config path/to/config.json
```

## Run A Small Batch

```bash
python -m mybot.eval.swebench --limit 3 --dataset princeton-nlp/SWE-bench_Lite
```

The command requires either `--instance-id` or `--limit` to avoid accidental full benchmark runs.

## Use A Local Instance File

If Hugging Face access is unstable, use a local `.jsonl` or `.json` file and bypass dataset download:

```json
{"instance_id":"example__repo-1","repo":"owner/repo","base_commit":"abc123","problem_statement":"Fix the bug."}
```

Run it with:

```bash
python -m mybot.eval.swebench --instances-file path/to/instances.jsonl --limit 1
```

The required fields are:

| Field | Meaning |
| --- | --- |
| `instance_id` | SWE-bench instance id or local task id |
| `repo` | GitHub repo in `owner/name` form |
| `base_commit` | Commit to checkout before running mybot |
| `problem_statement` | Issue text passed to mybot |

## Outputs

By default, output is written under:

```text
eval_runs/swebench/<timestamp>/<instance_id>/
  repo/
  patch.diff
  predictions.jsonl  # at the run root, shared by all instances in the run
  run-task.json
  report.json
  report.md
  final_answer.txt
```

Important report fields:

| Field | Meaning |
| --- | --- |
| `patch_non_empty` | Whether `git diff --binary` produced a patch |
| `modified_files` | Files changed by the agent |
| `run_result.request_count` | LLM requests used by `mybot run-task` |
| `run_result.duration_ms` | Headless agent runtime |
| `resolved` | Always `null` until official harness evaluation is added |
| `evaluation` | `not_run` in this patch-generator phase |

When `--max-attempts` is greater than 1, the adapter also performs lightweight
validation-quality checks between attempts. It inspects the generated patch,
infers direct existing test files from changed source file names, and feeds back
`VALIDATION INCOMPLETE` if the agent did not show that those related project
tests were run. This uses only repository-local files; it does not use official
SWE-bench FAIL_TO_PASS tests or official harness output.

By default, retries also run the inferred related existing tests directly with a
focused command such as `python -m pytest tests/test_config.py -q -x`. If that
command fails or times out, the adapter feeds the output back into the next
attempt as `RELATED TESTS FAILED`. Disable this with
`--no-auto-run-related-tests` when the local environment is too noisy.

## Predictions JSONL

Each run also writes a SWE-bench-style predictions file at:

```text
eval_runs/swebench/<timestamp>/predictions.jsonl
```

Each line has this shape:

```json
{"instance_id":"django__django-xxxxx","model_name_or_path":"mybot","model_patch":"diff --git ..."}
```

You can customize `model_name_or_path`:

```bash
python -m mybot.eval.swebench --limit 1 --model-name mybot-gpt-5.5
```

## Next Step

The adapter can optionally call the official SWE-bench harness after generating `predictions.jsonl`:

```bash
python -m mybot.eval.swebench --limit 1 --run-harness --harness-max-workers 1
```

To evaluate an existing `predictions.jsonl` without regenerating patches:

```bash
python -m mybot.eval.swebench --run-harness --predictions-path eval_runs/swebench/<timestamp>/predictions.jsonl
```

If the harness machine cannot access Hugging Face reliably, export the target SWE-bench instance to a local JSON file and pass it as `--dataset_name` to the official harness:

```bash
python - <<'PY'
import json
from datasets import load_dataset

instance_id = "astropy__astropy-12907"
ds = load_dataset("princeton-nlp/SWE-bench_Lite", split="test")
record = next(dict(x) for x in ds if x["instance_id"] == instance_id)
with open("official_harness_dataset.json", "w", encoding="utf-8") as f:
    json.dump([record], f, ensure_ascii=False, indent=2)
    f.write("\n")
PY

python -m swebench.harness.run_evaluation \
  --dataset_name official_harness_dataset.json \
  --split test \
  --predictions_path eval_runs/swebench/<timestamp>/predictions.jsonl \
  --instance_ids astropy__astropy-12907 \
  --max_workers 1 \
  --run_id mybot-smoke
```

This requires the official SWE-bench package and its Docker-based evaluation environment. It is usually better to run the harness in Linux / WSL2 / Docker rather than native Windows.

The harness outputs are written at the run root:

```text
eval_runs/swebench/<timestamp>/
  harness.stdout.txt
  harness.stderr.txt
  harness.result.json
```

Conceptual flow:

```text
patch.diff -> predictions.jsonl -> swebench.harness.run_evaluation -> resolved true/false
```
