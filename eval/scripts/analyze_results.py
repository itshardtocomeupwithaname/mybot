#!/usr/bin/env python3
"""Analyze results with crash vs partial breakdown."""
import json
from pathlib import Path

jl = sorted(Path("eval/results/full50_run1").iterdir())[-1] / "results.jsonl"
rows = [json.loads(l) for l in open(jl, encoding="utf-8") if l.strip()]

crashes = [r for r in rows if r["request_count"] == 0]
partial = [r for r in rows if r["request_count"] > 0 and not r["success"]]
passed = [r for r in rows if r["success"]]

print(f"PASS:  {len(passed)}")
print(f"FAIL (crash - 0 req):    {len(crashes)}")
for r in sorted(crashes, key=lambda x: x["task_id"]):
    err = r.get("error") or "?"
    print(f"  {r['task_id']}: {err[:90]}")

print(f"FAIL (ran but checks):   {len(partial)}")
for r in sorted(partial, key=lambda x: x["task_id"]):
    print(f"  {r['task_id']}: score={r['score']}/{r['max_score']}")
