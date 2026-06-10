#!/usr/bin/env python3
"""Fix the generator's embedded task definitions to match fixed generated files."""
import json
from pathlib import Path

gen = Path(__file__).resolve().parents[2] / "eval" / "scripts" / "generate_local_swebench.py"
suite = Path(__file__).resolve().parents[2] / "eval" / "suites" / "local_swebench"

text = gen.read_text(encoding="utf-8")

# Each task fix: find a unique old marker in the generator, replace surrounding """ block
fixes = [
    # gen_auth01: auth.py (removed time-based expiry, now Bearer off-by-one)
    ("gen_auth01", "auth.py",
     'import time\n\nTOKENS = {\n    "sess_aaa"',
     None),
    # gen_bill01: billing.py (wrong ops order)
    ("gen_bill01", "billing.py",
     'subtotal = qty * price\n    subtotal = subtotal - discount',
     None),
    # gen_valid01: email_check.py (removed regex, simple count check)
    ("gen_valid01", "email_check.py",
     'import re\n\nVALID_DOMAIN_RE',
     None),
    # gen_data02: group.py (added None guard)
    ("gen_data02", "group.py",
     'def group_by(items, key_fn):\n    groups = {}\n    for item in items:\n        k = key_fn(item)\n        if k not in groups:',
     'def group_by(items, key_fn):\n    groups = {}\n    for item in items:\n        k = key_fn(item)\n        if k is not None:\n            if k not in groups:'),
    # gen_math05: percent.py (integer division)
    ("gen_math05", "percent.py",
     'return (part / total) * 100',
     'return (part * 100) // total'),
    # gen_conf05: path_resolver.py (no-op normalize)
    ("gen_conf05", "path_resolver.py",
     'return path.replace("\\\\\\\\", "/")',
     'return path'),
    # gen_conv04: formatter.py (was markdown_table.py, changed entirely)
    ("gen_conv04", "formatter.py",
     'def render_table(header, rows):',
     None),
    # gen_api01: request_builder.py (simple string concat)
    ("gen_api01", "request_builder.py",
     "from urllib.parse import urlencode",
     None),
]

for tid, filename, old_marker, new_marker_override in fixes:
    seed_dir = suite / tid / "seed"
    new_content = (seed_dir / filename).read_text(encoding="utf-8")

    idx = text.find(old_marker)
    if idx == -1:
        print(f"ERROR: marker not found for {tid}/{filename}")
        continue

    # Find the opening """ before the marker (the content delimiter)
    search_start = max(0, idx - 2000)
    start = text.rfind('"""', search_start, idx)
    if start == -1:
        print(f"ERROR: opening quotes not found for {tid}")
        continue
    start += 3

    # Find the closing """ after the marker
    end = text.find('"""', idx)
    if end == -1:
        print(f"ERROR: closing quotes not found for {tid}")
        continue

    old_content = text[start:end]
    print(f"  {tid}/{filename}: {len(old_content)} -> {len(new_content)} chars")
    text = text[:start] + new_content + text[end:]

# Also fix specific smoke_test.py files that changed
smoke_fixes = [
    ("gen_auth01", "def main():\n    assert is_token_valid(ALWAYS_EXPIRED) is False",
     "def main():\n    assert get_user(\"Bearer alice-token\")"),
    ("gen_valid04", 'assert strong_password("Abcdef1!") is True\n    assert strong_password("abcdefgh") is False',
     'assert strong_password("Abcdef1!") is True\n    assert strong_password("Abcdefgh1") is False, "must require special char"'),
    ("gen_data02", 'assert "unknown" in groups or None in groups\n    assert len(groups.get("fruit", [])) == 2\n    assert len(groups.get("unknown", groups.get(None, []))) == 2',
     'assert len(groups.get("fruit", [])) == 2\n    assert len(groups.get(None, [])) == 2, "None-keyed items must be grouped"'),
    ("gen_conv04", 'from markdown_table import render_table\n\n\ndef main():\n    header = ["Name", "Age", "City"]',
     None),  # marker-based replacement
    ("gen_api04", 'info3 = pagination_info(100, 5, 20)\n    assert "prev" in info3["links"]\n    assert "next" in info3["links"]',
     'info3 = pagination_info(100, 5, 20)\n    assert "prev" in info3["links"]\n    assert "next" not in info3["links"], "last page should NOT have next"'),
]

for tid, old_marker, new_marker in smoke_fixes:
    seed_dir = suite / tid / "seed"
    new_smoke = (seed_dir / "smoke_test.py").read_text(encoding="utf-8")

    idx = text.find(old_marker)
    if idx == -1:
        print(f"ERROR: smoke marker not found for {tid}")
        continue

    # Find opening """ before the marker
    search_start = max(0, idx - 2000)
    start = text.rfind('"""', search_start, idx)
    if start == -1:
        print(f"ERROR: opening quotes for smoke not found for {tid}")
        continue
    start += 3

    # Find closing """ after the marker
    end = text.find('"""', idx)
    if end == -1:
        print(f"ERROR: closing quotes for smoke not found for {tid}")
        continue

    old_content = text[start:end]
    print(f"  {tid}/smoke_test.py: {len(old_content)} -> {len(new_smoke)} chars")
    text = text[:start] + new_smoke + text[end:]

# Fix ISSUE.md blocks that changed
issue_fixes = [
    ("gen_auth01", "The session token validator incorrectly allows tokens",
     "The `get_user` function fails to authenticate users because it strips the wrong"),
    ("gen_bill01", "discount is applied to the pre-quantity subtotal",
     "discount is applied to the unit price before multiplying by quantity"),
    ("gen_valid01", "sub.main",
     "more than one\ndot, such as `user@sub.example.com`."),
    ("gen_data02", "The `group_by` function crashes when some items have a None key value",
     "The `group_by` function silently drops items whose key function returns None."),
    ("gen_math05", "fractional results using integer division",
     "integer floor division, so fractions"),
    ("gen_conf05", "not normalize path separators, so paths with mixed \\\\ and / end up inconsistent",
     "function returns the path unchanged instead of\nnormalizing backslashes"),
    ("gen_conv04", "Markdown table renderer does not pad columns",
     "`enumerate_items` function formats an enumerated list starting from\nindex 0 instead of 1."),
    ("gen_api01", "request builder encodes query parameters twice",
     "URL builder concatenates query parameter values without URL-encoding them"),
    ("gen_api04", 'swaps "next" and "prev"',
     "generator includes a `next` link even on the last page."),
]

for tid, old_marker, new_marker in issue_fixes:
    old_marker_lower = old_marker.lower()
    idx = text.lower().find(old_marker_lower)
    if idx == -1:
        print(f"ERROR: issue marker not found for {tid}")
        continue
    
    # Read new issue from generated files
    new_issue = (suite / tid / "seed" / "ISSUE.md").read_text(encoding="utf-8")
    
    # Find opening """ before the marker
    search_start = max(0, idx - 3000)
    start = text.rfind('"""', search_start, idx)
    if start == -1:
        print(f"ERROR: opening quotes for issue not found for {tid}")
        continue
    start += 3
    
    # Find closing """ after the marker
    end = text.find('"""', idx)
    if end == -1:
        print(f"ERROR: closing quotes for issue not found for {tid}")
        continue
    
    old_issue = text[start:end]
    print(f"  {tid}/ISSUE.md: {len(old_issue)} -> {len(new_issue)} chars")
    text = text[:start] + new_issue + text[end:]

gen.write_text(text, encoding="utf-8")
print("Generator fix complete!")
