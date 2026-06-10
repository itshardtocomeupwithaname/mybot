#!/usr/bin/env python3
"""Print aggregated results from a results.jsonl file."""
import json
import sys
from pathlib import Path

result_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else sorted(Path("eval/results/full50_run1").iterdir())[-1]
jl = result_dir / "results.jsonl"

rows = []
with open(jl, encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if line:
            rows.append(json.loads(line))

total = len(rows)
passed = sum(1 for r in rows if r["success"])
total_req = sum(r["request_count"] for r in rows)
total_tools = sum(r["tool_call_count"] for r in rows)
total_ms = sum(r["duration_ms"] for r in rows)

print(f"Summary")
print(f"  Total:      {total} tasks")
print(f"  Pass:       {passed}")
print(f"  Fail:       {total - passed}")
print(f"  Pass rate:  {passed/total*100:.1f}%")
print(f"  Total req:  {total_req}")
print(f"  Total tool: {total_tools}")
print(f"  Total time: {total_ms/1000:.0f}s ({total_ms/1000/60:.1f}min)")
print(f"  Avg req:    {total_req/total:.1f}/task")
print(f"  Avg tools:  {total_tools/total:.1f}/task")
print(f"  Avg time:   {total_ms/total/1000:.0f}s/task")

print()
hdr = f"{'Domain':<10} {'Pass':>4} {'Fail':>4} {'Rate':>6} {'AvgReq':>6} {'AvgTools':>8} {'AvgTime':>7}"
print(hdr)
print("-" * len(hdr))

domains = {}
for r in rows:
    tid = r["task_id"]
    domain = tid.split("_")[1]
    domains.setdefault(domain, {"p": 0, "f": 0, "req": 0, "tools": 0, "ms": 0})
    d = domains[domain]
    if r["success"]:
        d["p"] += 1
    else:
        d["f"] += 1
    d["req"] += r["request_count"]
    d["tools"] += r["tool_call_count"]
    d["ms"] += r["duration_ms"]

for d, v in sorted(domains.items()):
    n = v["p"] + v["f"]
    rate = v["p"] / n * 100
    print(f"{d:<10} {v['p']:>4} {v['f']:>4} {rate:>5.0f}% {v['req']/n:>5.0f} {v['tools']/n:>7.0f} {v['ms']/n/1000:>6.0f}s")
