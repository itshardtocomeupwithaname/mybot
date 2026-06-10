#!/usr/bin/env python3
"""Fix 10 generated task directories whose smoke tests pass despite buggy code."""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[2] / "eval" / "suites" / "local_swebench"

FIXES = {}

# 1. gen_auth01 - replace entirely (time-based bug not testable)
FIXES["gen_auth01"] = {
    "auth.py": """USERS = {"alice-token": {"name": "alice"}, "bob-token": {"name": "bob"}}


def get_user(auth_header):
    if not auth_header:
        return None
    if auth_header.startswith("Bearer "):
        token = auth_header[6:]
        return USERS.get(token)
    return None


def require_auth(auth_header):
    user = get_user(auth_header)
    if user is None:
        raise PermissionError("unauthorized")
    return user
""",
    "smoke_test.py": """from auth import get_user, require_auth


def main():
    assert get_user("Bearer alice-token") == {"name": "alice"}
    assert get_user("Bearer bob-token") == {"name": "bob"}
    assert get_user("invalid") is None
    assert get_user(None) is None
    try:
        require_auth("Bad header")
        assert False, "should have raised"
    except PermissionError:
        pass
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    "ISSUE.md": """# Issue

The `get_user` function fails to authenticate users because it strips the wrong
number of characters from the `Bearer ` prefix when extracting the token.

**Expected:** `header[7:]` strips the full 7-char prefix ("Bearer ").
**Bug:** `header[6:]` strips only "Bearer" (6 chars), leaving a leading space
before the token so the lookup never matches.

Fix the slice index so tokens are extracted without the leading space.
""",
}

# 2. gen_bill01 - fix code to have actual bug: qty * (price - discount) instead of qty * price - discount
FIXES["gen_bill01"] = {
    "billing.py": """def line_total(line):
    qty = line.get("quantity", 0)
    price = float(line.get("unit_price", 0))
    discount = float(line.get("discount", 0))
    tax = float(line.get("tax_rate", 0))

    subtotal = qty * (price - discount)
    return round(subtotal * (1 + tax), 2)


def invoice_total(lines):
    return round(sum(line_total(l) for l in lines), 2)
""",
    "ISSUE.md": """# Issue

The discount is applied to the unit price before multiplying by quantity,
instead of being subtracted from the quantity * price subtotal.

**Expected:** subtotal = (qty * price) - discount
**Bug:** subtotal = qty * (price - discount)

Fix the order of operations so the discount is subtracted from the total,
not from the unit price.
""",
}

# 3. gen_valid01 - fix code: `domain.count(".") > 1` rejects multi-level domains
FIXES["gen_valid01"] = {
    "email_check.py": """def validate_email(email):
    if "@" not in email:
        return False
    local, domain = email.rsplit("@", 1)
    if not local or len(local) > 64:
        return False
    if domain.count(".") > 1:
        return False
    return True
""",
    "ISSUE.md": """# Issue

The email validator rejects addresses where the domain part has more than one
dot, such as `user@sub.example.com`.

**Expected:** Domains with any number of dot-separated levels are valid.
**Bug:** `domain.count(".") > 1` rejects multi-level domains.

Change the check to `domain.count(".") >= 1` so all proper domains are accepted.
""",
}

# 4. gen_valid04 - add test for missing special char
FIXES["gen_valid04"] = {
    "smoke_test.py": """from password_check import strong_password


def main():
    assert strong_password("Abcdef1!") is True
    assert strong_password("Abcdefgh1") is False, "must require special char"
    assert strong_password("abcdefgh") is False
    assert strong_password("ABCDEF1!") is False
    assert strong_password("Abcdefgh") is False
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
}

# 5. gen_data02 - fix code: `if k is not None:` silently drops None-keyed items
FIXES["gen_data02"] = {
    "group.py": """def group_by(items, key_fn):
    groups = {}
    for item in items:
        k = key_fn(item)
        if k is not None:
            if k not in groups:
                groups[k] = []
            groups[k].append(item)
    return groups


def count_by(items, key_fn):
    groups = group_by(items, key_fn)
    return {k: len(v) for k, v in groups.items()}
""",
    "smoke_test.py": """from group import count_by, group_by


def main():
    items = [
        {"cat": "fruit", "name": "apple"},
        {"cat": None, "name": "unknown1"},
        {"cat": "fruit", "name": "banana"},
        {"cat": None, "name": "unknown2"},
    ]
    groups = group_by(items, lambda x: x["cat"])
    assert len(groups.get("fruit", [])) == 2
    assert len(groups.get(None, [])) == 2, "None-keyed items must be grouped"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    "ISSUE.md": """# Issue

The `group_by` function silently drops items whose key function returns None.

**Expected:** Items with None key should be grouped under key None.
**Bug:** `if k is not None:` skips items with a None key, losing that data.

Remove the `k is not None` guard so all items are included in the groups.
""",
}

# 6. gen_math05 - use integer division //
FIXES["gen_math05"] = {
    "percent.py": """def percentage(part, total):
    if total == 0:
        return 0.0
    return (part * 100) // total


def ratio_to_percent(ratio):
    return percentage(ratio, 1)
""",
    "ISSUE.md": """# Issue

The `percentage` function uses integer floor division, so fractions
less than 1% (e.g., 1/1000) return 0 instead of 0.1%.

**Expected:** `(part * 100) / total` using float division.
**Bug:** `(part * 100) // total` uses integer floor division.

Change `//` to `/` to preserve fractional results.
""",
}

# 7. gen_conf05 - normalize_path is a no-op
FIXES["gen_conf05"] = {
    "path_resolver.py": """import os


def resolve_path(base, *parts):
    return os.path.join(base, *parts)


def normalize_path(path):
    return path
""",
    "ISSUE.md": """# Issue

The `normalize_path` function returns the path unchanged instead of
normalizing backslashes and mixed separators.

**Expected:** `"foo\\bar/baz"` -> `"foo/bar/baz"`.
**Bug:** The function is a no-op, returning `path` without any changes.

Implement separator normalization by replacing backslashes with `/`.
""",
}

# 8. gen_conv04 - enumerate starts at 0 instead of 1
FIXES["gen_conv04"] = {
    "formatter.py": """def enumerate_items(items):
    return [f"{i}. {item}" for i, item in enumerate(items)]
""",
    "smoke_test.py": """from formatter import enumerate_items


def main():
    result = enumerate_items(["a", "b", "c"])
    assert result == ["1. a", "2. b", "3. c"], f"got {result}"
    result2 = enumerate_items([])
    assert result2 == []
    result3 = enumerate_items(["only"])
    assert result3 == ["1. only"]
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    "ISSUE.md": """# Issue

The `enumerate_items` function formats an enumerated list starting from
index 0 instead of 1.

**Expected:** First item should be "1. ...".
**Bug:** `enumerate(items)` starts at 0, producing "0. ...".

Pass `start=1` to `enumerate()` so numbering starts at 1.
""",
}

# 9. gen_api01 - simple string concat without URL encoding
FIXES["gen_api01"] = {
    "request_builder.py": """def build_url(base_url, params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    sep = "&" if "?" in base_url else "?"
    return f"{base_url}{sep}{query}"
""",
    "smoke_test.py": """from request_builder import build_url


def main():
    url = build_url("http://example.com/api", {"q": "hello world"})
    assert "%20" in url or "+" in url.split("?")[1], f"must encode spaces: {url}"
    url2 = build_url("http://example.com/search", {"tag": "a&b"})
    parts = url2.split("?")
    assert "a%26b" in parts[1] or "a&amp;b" in parts[1], f"must encode &: {url2}"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    "ISSUE.md": """# Issue

The URL builder concatenates query parameter values without URL-encoding them,
so values containing spaces or special characters produce malformed URLs.

**Expected:** Special chars like spaces should be percent-encoded.
**Bug:** `f"{k}={v}"` with `v` containing spaces or `&` creates broken URLs.

Use `urllib.parse.urlencode()` to properly encode all parameter values.
""",
}

# 10. gen_api04 - next link on last page
FIXES["gen_api04"] = {
    "smoke_test.py": """from pagination_links import pagination_info, paginate


def main():
    info1 = pagination_info(100, 1, 20)
    assert "next" in info1["links"]
    assert "prev" not in info1["links"]

    info2 = pagination_info(100, 3, 20)
    assert "prev" in info2["links"]
    assert "next" in info2["links"]
    assert info2["links"]["prev"] == "?page=2"
    assert info2["links"]["next"] == "?page=4"

    info3 = pagination_info(100, 5, 20)
    assert "prev" in info3["links"]
    assert "next" not in info3["links"], "last page should NOT have next"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
}


def main():
    for task_id, files in FIXES.items():
        seed_dir = BASE / task_id / "seed"
        if not seed_dir.exists():
            print(f"SKIP {task_id}: not found")
            continue
        for fname, content in files.items():
            path = seed_dir / fname
            path.write_text(content.lstrip("\n"), encoding="utf-8")
            print(f"  {task_id}/seed/{fname}")
    print("Done fixing generated files")


if __name__ == "__main__":
    main()
