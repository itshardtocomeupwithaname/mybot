#!/usr/bin/env python3
"""Fix 10 tasks whose smoke tests pass despite buggy code (false negatives)."""
import re

GEN_PATH = __import__("pathlib").Path(__file__).resolve().parents[2] / "eval" / "scripts" / "generate_local_swebench.py"

FIXES = {}

FIXES["auth01"] = """auth01 = (
    "gen_auth01",
    "Bearer Token 解析偏移错误",
    """# Issue

The `get_user` function fails to authenticate users because it strips the wrong
number of characters from the `Bearer ` prefix when extracting the token.

**Expected:** `header[7:]` strips the full 7-char prefix (\"Bearer \").
**Bug:** `header[6:]` strips only \"Bearer\" (6 chars), leaving a leading space
before the token so the lookup never matches.

Fix the slice index so tokens are extracted without the leading space.
""",
    {
        "auth.py": """
USERS = {"alice-token": {"name": "alice"}, "bob-token": {"name": "bob"}}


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
        "smoke_test.py": """
from auth import get_user, require_auth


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
    },
    ["auth.py"],
)
"""

FIXES["bill01"] = """bill01 = (
    "gen_bill01",
    "折扣应用到单价而非小计",
    """# Issue

The discount is applied to the unit price before multiplying by quantity,
instead of being subtracted from the quantity × price subtotal.

**Expected:** subtotal = (qty * price) - discount
**Bug:** subtotal = qty * (price - discount)

Fix the order of operations so the discount is subtracted from the total,
not from the unit price.
""",
    {
        "billing.py": """
def line_total(line):
    qty = line.get("quantity", 0)
    price = float(line.get("unit_price", 0))
    discount = float(line.get("discount", 0))
    tax = float(line.get("tax_rate", 0))

    subtotal = qty * (price - discount)
    return round(subtotal * (1 + tax), 2)


def invoice_total(lines):
    return round(sum(line_total(l) for l in lines), 2)
""",
        "smoke_test.py": """
from billing import invoice_total, line_total


def main():
    assert line_total({"quantity": 3, "unit_price": 10, "discount": 5, "tax_rate": 0}) == 25.0
    assert line_total({"quantity": 2, "unit_price": 5, "discount": 2, "tax_rate": 0.1}) == 8.8
    lines = [
        {"quantity": 1, "unit_price": 100, "discount": 10, "tax_rate": 0.1},
        {"quantity": 2, "unit_price": 10, "discount": 0, "tax_rate": 0},
    ]
    assert invoice_total(lines) == 119.0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["billing.py"],
)
"""

FIXES["valid01"] = """valid01 = (
    "gen_valid01",
    "邮箱验证拒绝对多级域名",
    """# Issue

The email validator rejects addresses where the domain part has more than one
dot, such as `user@sub.example.com`.

**Expected:** Domains with any number of dot-separated levels are valid.
**Bug:** `domain.count(".") > 1` rejects multi-level domains.

Change the check to allow any domain with at least one dot.
""",
    {
        "email_check.py": """
def validate_email(email):
    if "@" not in email:
        return False
    local, domain = email.rsplit("@", 1)
    if not local or len(local) > 64:
        return False
    if domain.count(".") > 1:
        return False
    return True
""",
        "smoke_test.py": """
from email_check import validate_email


def main():
    assert validate_email("user@example.com") is True
    assert validate_email("user@sub.example.com") is True, "subdomain must be valid"
    assert validate_email("user@a.b.c.example.com") is True
    assert validate_email("invalid") is False
    assert validate_email("@example.com") is False
    assert validate_email("user@localhost") is False
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["email_check.py"],
)
"""

FIXES["valid04"] = """valid04 = (
    "gen_valid04",
    "密码强度检查不含特殊字符要求",
    """# Issue

The password strength checker does not require special characters,
so "Abcdefgh1" passes despite lacking a special character.

**Expected:** At least one special character from `!@#$%^&*`.
**Bug:** No special character check.

Add an `any()` check (`any(ch in "!@#$%^&*" for ch in password)`) to
reject passwords without special characters.
""",
    {
        "password_check.py": """
import re

UPPER = re.compile(r"[A-Z]")
LOWER = re.compile(r"[a-z]")
DIGIT = re.compile(r"[0-9]")


def strong_password(password):
    if len(password) < 8:
        return False
    if not UPPER.search(password):
        return False
    if not LOWER.search(password):
        return False
    if not DIGIT.search(password):
        return False
    return True
""",
        "smoke_test.py": """
from password_check import strong_password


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
    },
    ["password_check.py"],
)
"""

FIXES["data02"] = """data02 = (
    "gen_data02",
    "分组聚合遇到 None 键丢失数据",
    """# Issue

The `group_by` function silently drops items whose key function returns None.

**Expected:** Items with None key should be grouped under key None.
**Bug:** `if k is not None: groups[k] = [...]` skips None-keyed items.

Remove the `k is not None` guard so all items are included.
""",
    {
        "group.py": """
def group_by(items, key_fn):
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
        "smoke_test.py": """
from group import count_by, group_by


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
    },
    ["group.py"],
)
"""

FIXES["math05"] = """math05 = (
    "gen_math05",
    "百分比计算整数除法丢失精度",
    """# Issue

The `percentage` function uses integer floor division, so fractions
less than 1% (e.g., 1/1000) return 0 instead of 0.1%.

**Expected:** `(part * 100) / total` using float division.
**Bug:** `(part * 100) // total` uses integer floor division.

Change `//` to `/` to preserve fractional results.
""",
    {
        "percent.py": """
def percentage(part, total):
    if total == 0:
        return 0.0
    return (part * 100) // total


def ratio_to_percent(ratio):
    return percentage(ratio, 1)
""",
        "smoke_test.py": """
from percent import percentage, ratio_to_percent


def main():
    assert percentage(1, 1000) == 0.1, f"got {percentage(1, 1000)}"
    assert percentage(50, 100) == 50.0
    assert percentage(0, 100) == 0.0
    assert percentage(5, 0) == 0.0
    assert ratio_to_percent(0.25) == 25.0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["percent.py"],
)
"""

FIXES["conf05"] = """conf05 = (
    "gen_conf05",
    "路径解析未标准化分隔符",
    """# Issue

The `normalize_path` function returns the path unchanged instead of
normalizing backslashes and mixed separators.

**Expected:** `"foo\\\\bar/baz"` → `"foo/bar/baz"`.
**Bug:** The function is a no-op, returning `path` without changes.

Implement separator normalization by replacing backslashes with `/`.
""",
    {
        "path_resolver.py": """
import os


def resolve_path(base, *parts):
    return os.path.join(base, *parts)


def normalize_path(path):
    return path
""",
        "smoke_test.py": """
from path_resolver import normalize_path, resolve_path


def main():
    result2 = normalize_path("foo\\\\bar/baz")
    assert result2 == "foo/bar/baz", f"normalization failed: {result2!r}"
    result3 = normalize_path("a/b/c")
    assert result3 == "a/b/c"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["path_resolver.py"],
)
"""

FIXES["conv04"] = """conv04 = (
    "gen_conv04",
    "枚举列表从 0 开始编号",
    """# Issue

The `enumerate_items` function formats an enumerated list starting from
index 0 instead of 1.

**Expected:** First item should be `"1. ..."`.
**Bug:** `enumerate(items)` starts at 0, producing `"0. ..."`.

Pass `start=1` to `enumerate()` so numbering starts at 1.
""",
    {
        "formatter.py": """
def enumerate_items(items):
    return [f"{i}. {item}" for i, item in enumerate(items)]
""",
        "smoke_test.py": """
from formatter import enumerate_items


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
    },
    ["formatter.py"],
)
"""

FIXES["api01"] = """api01 = (
    "gen_api01",
    "URL 构建器未编码查询参数",
    """# Issue

The URL builder concatenates query parameter values without URL-encoding them,
so values containing spaces produce malformed URLs.

**Expected:** Special characters like spaces should be percent-encoded.
**Bug:** `f"{{k}}={{v}}"` with `v` containing spaces or `&` creates broken URLs.

Use `urllib.parse.urlencode()` to properly encode all parameter values.
""",
    {
        "request_builder.py": """
def build_url(base_url, params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    sep = "&" if "?" in base_url else "?"
    return f"{base_url}{sep}{query}"
""",
        "smoke_test.py": """
from request_builder import build_url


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
    },
    ["request_builder.py"],
)
"""

FIXES["api04"] = """api04 = (
    "gen_api04",
    "分页链接计算器在末页仍添加下一页链接",
    """# Issue

The pagination link generator includes a `next` link even on the last page.

**Expected:** On the last page, `next` should not be present in the links dict.
**Bug:** `links["next"]` is set unconditionally without checking `page < total_pages`.

Only add `next` when `page < total_pages`.
""",
    {
        "pagination_links.py": """
def paginate(total, page, per_page=20):
    total_pages = (total + per_page - 1) // per_page
    links = {}
    if page > 1:
        links["prev"] = f"?page={page - 1}"
    return links


def pagination_info(total, page, per_page=20):
    total_pages = (total + per_page - 1) // per_page
    links = paginate(total, page, per_page)
    links["next"] = f"?page={page + 1}"
    return {
        "page": page,
        "per_page": per_page,
        "total": total,
        "total_pages": total_pages,
        "links": links,
    }
""",
        "smoke_test.py": """
from pagination_links import pagination_info, paginate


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
    },
    ["pagination_links.py"],
)
"""


def main():
    text = GEN_PATH.read_text(encoding="utf-8")

    # Define replacements: variable name -> (old_marker, new_block)
    for var_name, new_block in FIXES.items():
        # Find the start of this variable assignment
        # Pattern: var_name = (\n    "...",\n    "Title",\n...
        start_marker = f"\n{var_name} = ("
        idx = text.find(start_marker)
        if idx == -1:
            print(f"ERROR: Could not find {var_name} in generator")
            continue

        # Find the end: "    [...],\n)\n" pattern (next var assignment or empty line)
        # The block ends with "    [...],\n)\n" followed by either another var or blank line
        search_from = idx + len(start_marker)
        # Find the closing "),\n" for this block
        depth = 1
        end_idx = -1
        i = search_from
        paren_count = 0
        in_triple = False
        while i < len(text):
            ch = text[i]
            if ch == '(' and not in_triple:
                paren_count += 1
            elif ch == ')' and not in_triple:
                paren_count -= 1
                if paren_count == 0:
                    end_idx = i + 1
                    break
            elif text[i:i+3] == '"""':
                in_triple = not in_triple
                i += 2
            i += 1

        if end_idx == -1:
            print(f"ERROR: Could not find end of {var_name} block")
            continue

        old_block = text[idx:end_idx]
        text = text.replace(old_block, new_block, 1)
        print(f"Fixed {var_name}")

    GEN_PATH.write_text(text, encoding="utf-8")
    print(f"\nDone. Wrote {GEN_PATH}")


if __name__ == "__main__":
    main()
