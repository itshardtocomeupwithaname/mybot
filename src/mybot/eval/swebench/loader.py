from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


DEFAULT_DATASET = "princeton-nlp/SWE-bench_Lite"
DEFAULT_SPLIT = "test"


@dataclass(frozen=True)
class SwebenchInstance:
    instance_id: str
    repo: str
    base_commit: str
    problem_statement: str
    patch: str | None = None
    test_patch: str | None = None
    fail_to_pass: str | None = None
    pass_to_pass: str | None = None

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "SwebenchInstance":
        return cls(
            instance_id=str(record["instance_id"]),
            repo=str(record["repo"]),
            base_commit=str(record["base_commit"]),
            problem_statement=str(record["problem_statement"]),
            patch=record.get("patch"),
            test_patch=record.get("test_patch"),
            fail_to_pass=record.get("FAIL_TO_PASS"),
            pass_to_pass=record.get("PASS_TO_PASS"),
        )


def _load_dataset(dataset: str, split: str):
    try:
        from datasets import load_dataset
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise RuntimeError(
            "SWE-bench adapter requires the optional dependency 'datasets'. "
            "Install it with: pip install -e .[swebench]"
        ) from exc
    return load_dataset(dataset, split=split)


def load_instances(
    *,
    dataset: str = DEFAULT_DATASET,
    split: str = DEFAULT_SPLIT,
    instance_id: str | None = None,
    limit: int | None = None,
) -> list[SwebenchInstance]:
    raw_dataset = _load_dataset(dataset, split)
    records: list[dict[str, Any]] = []
    for record in raw_dataset:
        if instance_id is not None and record.get("instance_id") != instance_id:
            continue
        records.append(dict(record))
        if limit is not None and len(records) >= limit:
            break

    if instance_id is not None and not records:
        raise RuntimeError(f"SWE-bench instance not found: {instance_id}")
    return [SwebenchInstance.from_record(record) for record in records]


def load_instances_file(
    path: Path,
    *,
    instance_id: str | None = None,
    limit: int | None = None,
) -> list[SwebenchInstance]:
    records = _read_instances_file(path)
    filtered: list[dict[str, Any]] = []
    for record in records:
        if instance_id is not None and record.get("instance_id") != instance_id:
            continue
        filtered.append(record)
        if limit is not None and len(filtered) >= limit:
            break

    if instance_id is not None and not filtered:
        raise RuntimeError(f"SWE-bench instance not found in {path}: {instance_id}")
    return [SwebenchInstance.from_record(record) for record in filtered]


def _read_instances_file(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise RuntimeError(f"instances file not found: {path}")
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]

    data = json.loads(text)
    if isinstance(data, list):
        return [dict(record) for record in data]
    if isinstance(data, dict):
        if isinstance(data.get("instances"), list):
            return [dict(record) for record in data["instances"]]
        return [data]
    raise RuntimeError(f"unsupported instances file format: {path}")
