#!/usr/bin/env python3
"""Sync generator definitions from fixed generated task files."""
import json
from pathlib import Path

GEN_PATH = Path(__file__).resolve().parents[2] / "eval" / "scripts" / "generate_local_swebench.py"
SUITE_DIR = Path(__file__).resolve().parents[2] / "eval" / "suites" / "local_swebench"

FAULTY_TASKS = [
    "gen_auth01", "gen_bill01", "gen_valid01", "gen_valid04",
    "gen_data02", "gen_math05", "gen_conf05", "gen_conv04",
    "gen_api01", "gen_api04",
]


def make_task_tuple(task_id):
    """Build the Python source for a task tuple from fixed seed files."""
    seed_dir = SUITE_DIR / task_id / "seed"
    with open(SUITE_DIR / task_id / "task.json", "r", encoding="utf-8") as f:
        cfg = json.load(f)
    title = cfg["title"]
    issue = (seed_dir / "ISSUE.md").read_text(encoding="utf-8")
    patch_paths = [
        ch["paths"][0] for ch in cfg["checks"]
        if ch["type"] == "modified_files_only"
    ]
    files = {}
    for p in seed_dir.glob("*.py"):
        files[p.name] = p.read_text(encoding="utf-8")

    # Build tuple source
    lines = []
    lines.append(f'("{task_id}",')
    lines.append(f'    {json.dumps(title, ensure_ascii=False)},')
    lines.append('    """# Issue')
    for line in issue.strip().split("\n"):
        lines.append(line)
    lines.append('""",')
    lines.append("    {")
    file_entries = []
    for fname, content in files.items():
        escaped = content.replace("\\", "\\\\").replace('"""', '\\"""')
        file_entries.append(f'        "{fname}": """{escaped}""",')
    lines.append("\n".join(file_entries))
    lines.append("    },")
    lines.append(f"    {json.dumps(patch_paths)},")
    lines.append(")")
    return "\n".join(lines)


def find_task_ranges(text):
    """Find (start_offset, end_offset) for each task definition."""
    tasks = {}
    lines = text.split("\n")
    for i, line in enumerate(lines):
        stripped = line.strip()
        # Match "var_name = ("
        for prefix in ["auth", "bill", "valid", "data", "str", "math", "search", "conf", "conv", "api"]:
            for suffix in ["01", "02", "03", "04", "05"]:
                target = f"{prefix}{suffix}"
                if stripped == f"{target} = (":
                    tasks[target] = {"start": i}
                    break
    # Find ends
    sorted_names = sorted(tasks.keys(), key=lambda n: tasks[n]["start"])
    for idx, name in enumerate(sorted_names):
        if idx + 1 < len(sorted_names):
            next_name = sorted_names[idx + 1]
            tasks[name]["end"] = tasks[next_name]["start"]
        else:
            tasks[name]["end"] = len(lines)
    return tasks


def main():
    text = GEN_PATH.read_text(encoding="utf-8")
    tasks = find_task_ranges(text)

    for task_id in FAULTY_TASKS:
        var_name = task_id  # var name matches task id
        if var_name not in tasks:
            print(f"SKIP {var_name}: not found in generator")
            continue

        # Build new block
        new_tuple = make_task_tuple(task_id)
        block = f"\n{var_name} = (\n{new_tuple}\n"
        # Replace the old block with new one
        line_text = text.split("\n")
        start = tasks[var_name]["start"]
        end = tasks[var_name]["end"]
        old_block = "\n".join(line_text[start:end])
        new_block = f"{var_name} = ({new_tuple})"
        text = text.replace(old_block, new_block, 1)
        print(f"Fixed {var_name}")

    GEN_PATH.write_text(text, encoding="utf-8")
    print(f"\nGenerator updated: {GEN_PATH}")


if __name__ == "__main__":
    main()
