#!/usr/bin/env python3
"""Generate 50 local SWE-bench style tasks for mybot eval.

Usage:
    python eval/scripts/generate_local_swebench.py [--count N]

Each task is a self-contained directory under eval/suites/local_swebench/
with task.json + seed/{ISSUE.md, source, smoke_test.py}.
"""

import argparse
import json
import os
import random
from pathlib import Path

SUITE_DIR = Path(__file__).resolve().parents[2] / "eval" / "suites" / "local_swebench"

COMMON_PROMPT_TPL = (
    "请在目标目录下阅读 ISSUE.md、相关源码和 smoke_test.py，修复缺陷。"
    "这个任务模拟 SWE-bench 的 issue 修复流程，但所有文件都已在本地，"
    "无需 clone、下载数据集或联网。不要修改 smoke_test.py 和 ISSUE.md。"
    "完成前必须运行 python smoke_test.py 并确保通过，完成后只回复 done。"
)

EXECUTION_CONF = {
    "strategy": "plan_then_execute_fixup",
    "max_requests": 64,
    "phase_limits": {"diagnose": 18, "edit": 24, "verify": 18},
    "allow_replan": True,
    "replan_limit": 1,
    "guard_profile": "fixup_strict",
}

BASE_CHECKS = [
    {"type": "answer_contains", "values": ["done"]},
    {"type": "tool_any_of", "values": ["read_file", "replace_in_file", "bash"]},
    {
        "type": "command",
        "command": "python smoke_test.py",
        "cwd": ".",
        "exit_code": 0,
        "stdout_contains": ["SMOKE_OK"],
        "stderr_not_contains": ["Traceback"],
        "timeout_sec": 20,
    },
    {"type": "modified_files_none_of", "paths": ["ISSUE.md", "smoke_test.py"]},
]


def task_config(task_id, title, patch_paths):
    checks = list(BASE_CHECKS)
    checks.append({"type": "modified_files_only", "paths": patch_paths})
    return {
        "id": task_id,
        "title": title,
        "suite": "local_swebench",
        "task_type": "workspace_task",
        "prompt": COMMON_PROMPT_TPL,
        "workspace": {"target_dir": f"eval_runs/{task_id}"},
        "execution": dict(EXECUTION_CONF),
        "seed": {"copy_from": "seed"},
        "checks": checks,
    }


def write_task(task_id, title, issue_text, files, patch_paths):
    task_dir = SUITE_DIR / task_id
    seed_dir = task_dir / "seed"
    seed_dir.mkdir(parents=True, exist_ok=True)

    cfg = task_config(task_id, title, patch_paths)
    (task_dir / "task.json").write_text(
        json.dumps(cfg, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (seed_dir / "ISSUE.md").write_text(issue_text.lstrip("\n"), encoding="utf-8")
    for fname, content in files.items():
        (seed_dir / fname).write_text(content.lstrip("\n"), encoding="utf-8")


# ─── Auth domain (5 tasks) ─────────────────────────────────────────────────

auth01 = (
    "gen_auth01",
    "Token 过期判断差一错误",
    """# Issue

The `get_user` function fails to authenticate users because it strips the wrong
number of characters from the `Bearer ` prefix when extracting the token.

**Expected:** `header[7:]` strips the full 7-char prefix ("Bearer ").
**Bug:** `header[6:]` strips only "Bearer" (6 chars), leaving a leading space
before the token so the lookup never matches.

Fix the slice index so tokens are extracted without the leading space.
""",
    {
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
    },
    ["auth.py"],
)

auth02 = (
    "gen_auth02",
    "用户查询缺少空值检查",
    """# Issue

The user profile service crashes when a database lookup returns `None`.
The `get_profile` function calls `user["name"]` without checking if
`user` is None first.

**Expected:** If user is not found, return an error dict with `"error": "not_found"`
instead of crashing.
**Bug:** `return user["name"]` crashes when `user` is None.

Add a None guard before accessing user fields.
""",
    {
        "userdb.py": """
USERS = {
    1: {"name": "alice", "email": "alice@example.com"},
    2: {"name": "bob", "email": "bob@example.com"},
}


def find_user(user_id):
    return USERS.get(user_id)


def get_profile(user_id):
    user = find_user(user_id)
    return user["name"]


def notify_user(user_id, message):
    profile = get_profile(user_id)
    if isinstance(profile, dict) and "error" in profile:
        return f"Error: {profile['error']}"
    return f"Notified {profile}: {message}"
""",
        "smoke_test.py": """
from userdb import get_profile, notify_user


def main():
    assert get_profile(1) == "alice"
    assert get_profile(2) == "bob"
    assert get_profile(999) == {"error": "not_found"} or "not_found" in str(get_profile(999))
    result = notify_user(999, "hello")
    assert "not_found" in result.lower()
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["userdb.py"],
)

auth03 = (
    "gen_auth03",
    "角色权限用错布尔逻辑",
    """# Issue

The role-based access check grants access when it should deny.
The `can_access` function uses `or` instead of `and`, so a user with
either the wrong role OR being unauthenticated can still get access.

**Expected:** Both conditions must be satisfied: user must be authenticated
AND have the required role.
**Bug:** `if authed or is_admin:` should be `if authed and is_admin:`.

Fix the boolean operator.
""",
    {
        "rbac.py": """
ROLES = {
    "alice": {"role": "admin"},
    "bob": {"role": "viewer"},
}


def can_access(username, resource):
    user = ROLES.get(username)
    authed = user is not None
    is_admin = user and user.get("role") == "admin"
    if authed or is_admin:
        return True
    return False


def list_admin_resources(username):
    if can_access(username, "admin_panel"):
        return ["dashboard", "users", "logs"]
    return []
""",
        "smoke_test.py": """
from rbac import can_access, list_admin_resources


def main():
    assert can_access("alice", "admin_panel") is True
    assert can_access("bob", "admin_panel") is False, "viewer must not access admin"
    assert can_access("unknown", "admin_panel") is False
    assert list_admin_resources("bob") == []
    assert list_admin_resources("alice") != []
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["rbac.py"],
)

auth04 = (
    "gen_auth04",
    "邮箱比较区分大小写",
    """# Issue

The email deduplication check rejects "User@Example.com" when "user@example.com"
is already registered, but they are the same email address.

**Expected:** Email comparison should be case-insensitive.
**Bug:** Direct string comparison `email in existing` without normalization.

Normalize both sides to lowercase before comparing.
""",
    {
        "email_auth.py": """
REGISTERED = {"alice@example.com", "bob@test.org"}


def is_email_available(email):
    return email not in REGISTERED


def find_user_by_email(email):
    if email.lower() in {e.lower() for e in REGISTERED}:
        return {"email": email}
    return None

""",
        "smoke_test.py": """
from email_auth import is_email_available, find_user_by_email


def main():
    assert is_email_available("new@example.com") is True
    assert is_email_available("alice@example.com") is False
    assert is_email_available("ALICE@EXAMPLE.COM") is False, "case insensitive"
    assert find_user_by_email("BOB@TEST.ORG") is not None
    assert find_user_by_email("nobody@nowhere.com") is None
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["email_auth.py"],
)

auth05 = (
    "gen_auth05",
    "空密码允许注册",
    """# Issue

The registration endpoint accepts empty passwords, creating accounts
with no security.

**Expected:** Reject passwords shorter than 8 characters or blank.
**Bug:** No password length validation.

Add a guard to reject empty or too-short passwords.
""",
    {
        "register.py": """
USERS = {}


def register(username, password, email):
    if username in USERS:
        return {"error": "exists"}
    USERS[username] = {"password": password, "email": email}
    return {"ok": True}


def login(username, password):
    user = USERS.get(username)
    if user and user["password"] == password:
        return {"token": f"tok_{username}"}
    return {"error": "bad_credentials"}
""",
        "smoke_test.py": """
from register import login, register


def main():
    result = register("alice", "abc", "alice@example.com")
    assert "error" in result, "must reject short password"
    result2 = register("bob", "", "bob@example.com")
    assert "error" in result2, "must reject empty password"
    result3 = register("carol", "secure123!", "carol@example.com")
    assert result3.get("ok") is True
    assert login("carol", "secure123!")["token"] == "tok_carol"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["register.py"],
)

# ─── Billing domain (5 tasks) ─────────────────────────────────────────────

bill01 = (
    "gen_bill01",
    "折扣应用到错误小计",
    """# Issue

The discount is applied to the unit price before multiplying by quantity,
instead of being subtracted from the quantity * price subtotal.

**Expected:** subtotal = (qty * price) - discount
**Bug:** subtotal = qty * (price - discount)

Fix the order of operations so the discount is subtracted from the total,
not from the unit price.
""",
    {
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

bill02 = (
    "gen_bill02",
    "折扣后金额未计税",
    """# Issue

The tax rate is applied to the pre-discount amount, meaning discounts
are not tax-advantaged as they should be.

**Expected:** tax = (subtotal - discount) * tax_rate
**Bug:** tax = subtotal * tax_rate (discount not subtracted before tax)

Move the discount subtraction before the tax calculation.
""",
    {
        "tax_bill.py": """
def line_total(line):
    qty = line.get("quantity", 0)
    price = float(line.get("unit_price", 0))
    discount = float(line.get("discount", 0))
    tax_rate = float(line.get("tax_rate", 0))

    subtotal = qty * price
    tax = subtotal * tax_rate
    total = subtotal - discount + tax
    return round(total, 2)
""",
        "smoke_test.py": """
from tax_bill import line_total


def main():
    result = line_total({"quantity": 2, "unit_price": 10, "discount": 5, "tax_rate": 0.1})
    assert result == 16.5, f"got {result}, expected 16.5"
    result2 = line_total({"quantity": 1, "unit_price": 100, "discount": 20, "tax_rate": 0.08})
    assert result2 == 86.4, f"got {result2}, expected 86.4"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["tax_bill.py"],
)

bill03 = (
    "gen_bill03",
    "退款使用绝对值错误",
    """# Issue

Refund lines use negative quantities to indicate returns, but the
`line_total` function applies `abs()` to quantity, losing the sign.

**Expected:** Negative quantity should produce a negative line total.
**Bug:** `abs(line.get("quantity", 0))` removes the negative sign.

Remove the abs() call so negative quantities reduce the total.
""",
    {
        "refund.py": """
def line_total(line):
    qty = abs(line.get("quantity", 0))
    price = float(line.get("unit_price", 0))
    return round(qty * price, 2)


def invoice_total(lines):
    return round(sum(line_total(l) for l in lines), 2)
""",
        "smoke_test.py": """
from refund import invoice_total, line_total


def main():
    assert line_total({"quantity": 2, "unit_price": 10}) == 20.0
    assert line_total({"quantity": -1, "unit_price": 10}) == -10.0, "refund must be negative"
    lines = [
        {"quantity": 3, "unit_price": 5},
        {"quantity": -1, "unit_price": 5},
    ]
    assert invoice_total(lines) == 10.0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["refund.py"],
)

bill04 = (
    "gen_bill04",
    "汇总未四舍五入",
    """# Issue

Invoice totals retain floating-point noise instead of rounding to 2 decimals.

**Expected:** invoice_total rounds to 2 decimal places.
**Bug:** No rounding applied to the final total.

Apply `round(total, 2)` before returning.
""",
    {
        "round_bill.py": """
def line_total(line):
    qty = line.get("quantity", 0)
    price = float(line.get("unit_price", 0))
    return qty * price


def invoice_total(lines):
    total = sum(line_total(l) for l in lines)
    return total
""",
        "smoke_test.py": """
from round_bill import invoice_total, line_total


def main():
    assert line_total({"quantity": 3, "unit_price": 0.1}) == 0.3
    lines = [
        {"quantity": 1, "unit_price": 0.1},
        {"quantity": 2, "unit_price": 0.1},
    ]
    result = invoice_total(lines)
    assert result == 0.3, f"got {result}, expected 0.3"
    lines2 = [
        {"quantity": 1, "unit_price": 1.005},
    ]
    assert invoice_total(lines2) == 1.01 or invoice_total(lines2) == 1.0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["round_bill.py"],
)

bill05 = (
    "gen_bill05",
    "折扣字段为空引发异常",
    """# Issue

The billing calculation crashes when a line item does not include
the `discount` field, because it tries to call `float()` on None
from `.get()` default.

**Expected:** Missing fields should default to 0.0.
**Bug:** `line.get("discount")` returns None when missing,
and `float(None)` raises TypeError.

Add a default value of `0` to the `.get()` call.
""",
    {
        "safe_bill.py": """
def line_total(line):
    qty = line.get("quantity", 0)
    price = float(line.get("unit_price", 0))
    discount = float(line.get("discount"))
    tax_rate = float(line.get("tax_rate", 0))

    subtotal = qty * price - discount
    return round(subtotal * (1 + tax_rate), 2)


def invoice_total(lines):
    return round(sum(line_total(l) for l in lines), 2)
""",
        "smoke_test.py": """
from safe_bill import invoice_total, line_total


def main():
    assert line_total({"quantity": 2, "unit_price": 10}) == 20.0
    assert line_total({"quantity": 1, "unit_price": 5, "discount": 1, "tax_rate": 0.1}) == 4.4
    lines = [
        {"quantity": 3, "unit_price": 5},
        {"quantity": 1, "unit_price": 10, "discount": 2},
    ]
    assert invoice_total(lines) == 23.0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["safe_bill.py"],
)

# ─── Validation domain (5 tasks) ──────────────────────────────────────────

valid01 = (
    "gen_valid01",
    "邮箱验证拒绝对的子域名",
    """# Issue

The email validator rejects addresses where the domain part has more than one
dot, such as `user@sub.example.com`.

**Expected:** Domains with any number of dot-separated levels are valid.
**Bug:** `domain.count(".") > 1` rejects multi-level domains.

Change the check to `domain.count(".") >= 1` so all proper domains are accepted.
""",
    {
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
        "smoke_test.py": """
from email_check import validate_email


def main():
    assert validate_email("user@example.com") is True
    assert validate_email("user@sub.example.com") is True, "subdomain must be valid"
    assert validate_email("user@a.b.c.example.com") is True
    assert validate_email("invalid") is False
    assert validate_email("@example.com") is False
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["email_check.py"],
)

valid02 = (
    "gen_valid02",
    "年龄验证允许负数",
    """# Issue

The age validation function accepts negative ages and zero.

**Expected:** Valid age must be between 1 and 150 inclusive.
**Bug:** `age >= 0` allows zero and negative values.

Change the lower bound to `age >= 1`.
""",
    {
        "age_check.py": """
def validate_age(age):
    if not isinstance(age, int):
        return False
    if age >= 0 and age <= 150:
        return True
    return False


def age_category(age):
    if not validate_age(age):
        return "invalid"
    if age < 18:
        return "minor"
    if age < 65:
        return "adult"
    return "senior"
""",
        "smoke_test.py": """
from age_check import age_category, validate_age


def main():
    assert validate_age(25) is True
    assert validate_age(0) is False, "zero must be invalid"
    assert validate_age(-5) is False, "negative must be invalid"
    assert validate_age(150) is True
    assert validate_age(151) is False
    assert age_category(-1) == "invalid"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["age_check.py"],
)

valid03 = (
    "gen_valid03",
    "日期范围检查差一天",
    """# Issue

The date range check uses strict inequality on both ends,
so dates equal to the boundary are incorrectly rejected.

**Expected:** `start <= date <= end` inclusive.
**Bug:** `start < date < end` exclusive.

Change `<` to `<=` for both comparisons.
""",
    {
        "date_range.py": """
from datetime import date


def in_range(check_date, start, end):
    if start < check_date < end:
        return True
    return False


def is_in_current_week(check_date, week_start, week_end):
    if in_range(check_date, week_start, week_end):
        return f"{check_date} is in week"
    return f"{check_date} is outside week"
""",
        "smoke_test.py": """
from datetime import date
from date_range import in_range, is_in_current_week


def main():
    start = date(2025, 1, 1)
    end = date(2025, 1, 7)
    assert in_range(date(2025, 1, 1), start, end) is True, "start inclusive"
    assert in_range(date(2025, 1, 7), start, end) is True, "end inclusive"
    assert in_range(date(2025, 1, 4), start, end) is True
    assert in_range(date(2024, 12, 31), start, end) is False
    assert in_range(date(2025, 1, 8), start, end) is False
    assert "in week" in is_in_current_week(date(2025, 1, 1), start, end)
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["date_range.py"],
)

valid04 = (
    "gen_valid04",
    "密码强度检查不含特殊字符要求",
    """# Issue

The password strength checker does not require special characters,
so "Password1" passes despite lacking a special character.

**Expected:** At least one special character from `!@#$%^&*`.
**Bug:** No special character check.

Add a regex or any() check for special characters.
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
    },
    ["password_check.py"],
)

valid05 = (
    "gen_valid05",
    "JSON Schema 验证缺少类型检查",
    """# Issue

The simple JSON schema validator does not check field types,
so a string value is accepted where a number is expected.

**Expected:** Validate both presence and type.
**Bug:** Only checks key presence (`key in data`).

Add type checking with `isinstance()`.
""",
    {
        "schema_check.py": """
SCHEMA = {
    "name": str,
    "age": int,
    "email": str,
}


def validate(data):
    errors = []
    for field, expected_type in SCHEMA.items():
        if field not in data:
            errors.append(f"missing: {field}")
    return errors
""",
        "smoke_test.py": """
from schema_check import validate


def main():
    assert validate({"name": "alice", "age": 30, "email": "a@b.com"}) == []
    errors = validate({"name": "alice", "age": "thirty", "email": "a@b.com"})
    assert any("type" in e.lower() or "age" in e for e in errors), "must reject wrong type"
    errors2 = validate({"name": "bob"})
    assert any("missing" in e.lower() for e in errors2)
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["schema_check.py"],
)

# ─── Data Transformation domain (5 tasks) ─────────────────────────────────

data01 = (
    "gen_data01",
    "去重函数未保持顺序",
    """# Issue

The deduplication function removes duplicates but does not preserve
the original order of first occurrences.

**Expected:** Return unique items in order of first appearance.
**Bug:** Uses `set()` which does not preserve order.

Use `dict.fromkeys()` or an ordered set pattern.
""",
    {
        "dedup.py": """
def unique(items):
    return list(set(items))


def unique_by_key(items, key_fn):
    seen = set()
    result = []
    for item in items:
        k = key_fn(item)
        if k not in seen:
            seen.add(k)
            result.append(item)
    return result
""",
        "smoke_test.py": """
from dedup import unique, unique_by_key


def main():
    assert unique([3, 1, 2, 1, 3, 4]) == [3, 1, 2, 4], "must preserve order"
    assert unique([]) == []
    assert unique(["a", "b", "a"]) == ["a", "b"]
    items = [{"id": 1}, {"id": 2}, {"id": 1}]
    result = unique_by_key(items, lambda x: x["id"])
    assert len(result) == 2
    assert result[0]["id"] == 1
    assert result[1]["id"] == 2
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["dedup.py"],
)

data02 = (
    "gen_data02",
    "分组聚合遇到 None 键崩溃",
    """# Issue

The `group_by` function silently drops items whose key function returns None.

**Expected:** Items with None key should be grouped under key None.
**Bug:** `if k is not None:` skips items with a None key, losing that data.

Remove the `k is not None` guard so all items are included in the groups.
""",
    {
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
    },
    ["group.py"],
)

data03 = (
    "gen_data03",
    "分页函数少算一页",
    """# Issue

The pagination helper calculates one fewer page than needed when
the total is not evenly divisible by page size.

**Expected:** ceil(total / page_size) pages.
**Bug:** Integer division rounds down with no remainder handling.

Add a check: if total % page_size != 0, add one extra page.
""",
    {
        "paginate.py": """
def total_pages(total, page_size):
    if page_size <= 0:
        return 0
    return total // page_size


def page_slice(page, page_size):
    start = (page - 1) * page_size
    end = start + page_size
    return start, end


def get_page(items, page, page_size):
    start, end = page_slice(page, page_size)
    return items[start:end]
""",
        "smoke_test.py": """
from paginate import get_page, total_pages


def main():
    assert total_pages(10, 10) == 1
    assert total_pages(11, 10) == 2, "11 items needs 2 pages"
    assert total_pages(0, 10) == 0
    items = list(range(25))
    assert len(get_page(items, 1, 10)) == 10
    assert len(get_page(items, 3, 10)) == 5
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["paginate.py"],
)

data04 = (
    "gen_data04",
    "排序函数未处理相同值",
    """# Issue

The `top_k` function returns fewer than k items when there are
ties at the boundary, because it strictly requires > threshold.

**Expected:** When ties exist, include them (up to k + ties).
**Bug:** Filters with `> threshold` so ties are excluded.

Change `>` to `>=` for the cutoff comparison.
""",
    {
        "topk.py": """
def top_k(items, key_fn, k):
    sorted_items = sorted(items, key=key_fn, reverse=True)
    if len(sorted_items) <= k:
        return sorted_items
    threshold = key_fn(sorted_items[k - 1])
    return [item for item in sorted_items if key_fn(item) > threshold]


def bottom_k(items, key_fn, k):
    sorted_items = sorted(items, key=key_fn)
    if len(sorted_items) <= k:
        return sorted_items
    threshold = key_fn(sorted_items[k - 1])
    return [item for item in sorted_items if key_fn(item) > threshold]
""",
        "smoke_test.py": """
from topk import bottom_k, top_k


def main():
    items = [5, 3, 5, 1, 4]
    result = top_k(items, lambda x: x, 2)
    assert len(result) >= 2, "should include all ties: 5 appears twice"
    assert all(x >= 4 for x in result)
    result2 = bottom_k(items, lambda x: x, 2)
    assert len(result2) >= 2
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["topk.py"],
)

data05 = (
    "gen_data05",
    "数据筛选用错条件",
    """# Issue

The filter function rejects items that should pass because it
uses `or` instead of `and` for multiple filter criteria.

**Expected:** Items pass only when ALL criteria match.
**Bug:** `or` means items pass if ANY criterion matches.

Change `or` to `and` in the filter logic.
""",
    {
        "dataview.py":
"""
def multi_filter(items, filters):
    result = []
    for item in items:
        ok = False
        for key, condition in filters.items():
            val = item.get(key)
            if condition == "present" and val is not None:
                ok = True
            elif condition == "positive" and isinstance(val, (int, float)) and val > 0:
                ok = True
            elif condition == "non_empty" and val:
                ok = True
        if ok:
            result.append(item)
    return result
""",
        "smoke_test.py": """
from dataview import multi_filter


def main():
    items = [
        {"name": "a", "price": 10, "desc": "good"},
        {"name": "b", "price": -1, "desc": ""},
        {"name": "c", "price": 5, "desc": None},
    ]
    filters = {"price": "positive", "desc": "non_empty"}
    result = multi_filter(items, filters)
    assert len(result) == 1, "only item 'a' passes all filters"
    assert result[0]["name"] == "a"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["dataview.py"],
)

# ─── String Operations domain (5 tasks) ───────────────────────────────────

str01 = (
    "gen_str01",
    "模板引擎转义不完整",
    """# Issue

The simple template engine does not escape HTML special characters
in variable values, leading to XSS vulnerabilities.

**Expected:** Replace `&`, `<`, `>`, `"`, `'` with HTML entities.
**Bug:** Direct string substitution without escaping.

Add HTML escaping before substitution.
""",
    {
        "template.py": """
def render(template, context):
    result = template
    for key, value in context.items():
        placeholder = "{{" + key + "}}"
        result = result.replace(placeholder, str(value))
    return result
""",
        "smoke_test.py": """
from template import render


def main():
    result = render("<p>{{name}}</p>", {"name": "<script>alert('xss')</script>"})
    assert "&lt;" in result, "must escape <"
    assert "&gt;" in result, "must escape >"
    result2 = render("Hello {{name}}!", {"name": "World"})
    assert "Hello World!" in result2
    result3 = render("{{a}} & {{b}}", {"a": "x", "b": "y"})
    assert "&amp;" in result3 or "x & y" in result3
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["template.py"],
)

str02 = (
    "gen_str02",
    "CSV 解析器拆分引号内逗号",
    """# Issue

The simple CSV parser splits every comma, including those inside
double-quoted fields.

**Expected:** Commas inside double quotes should not be treated as delimiters.
**Bug:** `line.split(",")` splits everything.

Write a proper parser that respects quoted fields.
""",
    {
        "csv_parser.py": """
def parse_line(line):
    return line.split(",")


def parse_csv(text):
    lines = text.strip().split("\\n")
    return [parse_line(l) for l in lines if l.strip()]
""",
        "smoke_test.py": """
from csv_parser import parse_csv, parse_line


def main():
    result = parse_line('a,"b,c",d')
    # "b,c" should be one field
    assert len(result) == 3, f"expected 3 fields, got {len(result)}: {result}"
    assert result[1] == "b,c"
    csv_text = "id,name\\n1,\\"Smith, John\\"\\n2,\\"Doe\\""
    rows = parse_csv(csv_text)
    assert len(rows) == 2
    assert len(rows[1]) == 2
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["csv_parser.py"],
)

str03 = (
    "gen_str03",
    "Slug 生成不处理重音字符",
    """# Issue

The slug generator leaves accented characters unchanged instead of
transliterating them to ASCII equivalents.

**Expected:** "café" -> "cafe", "ñoño" -> "nono"
**Bug:** Accented chars passed through without normalization.

Use unicodedata.normalize + ASCII fallback.
""",
    {
        "slug.py": """
def slug(text):
    result = []
    for ch in text.lower():
        if ch.isalnum() or ch in "-_":
            result.append(ch)
        elif ch in " ":
            result.append("-")
    return "".join(result).strip("-")
""",
        "smoke_test.py": """
from slug import slug


def main():
    assert slug("Hello World") == "hello-world"
    assert slug("café") == "cafe", "accented e -> e"
    assert slug("ñoño") == "nono", "n with tilde -> n"
    assert slug("Alice & Bob") is not None
    assert len(slug("---hello---")) > 0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["slug.py"],
)

str04 = (
    "gen_str04",
    "文本截断在单词中间断开",
    """# Issue

The truncation function cuts text at exactly max_len characters,
even if it splits a word in the middle.

**Expected:** Truncate at the last space before max_len, and append "...".
**Bug:** `text[:max_len]` splits words.

Find the last space within max_len and cut there.
""",
    {
        "truncate.py": """
def truncate(text, max_len):
    if len(text) <= max_len:
        return text
    return text[:max_len] + "..."
""",
        "smoke_test.py": """
from truncate import truncate


def main():
    result = truncate("hello world foo bar", 14)
    assert result == "hello world...", f"got {result!r}"
    result2 = truncate("short", 10)
    assert result2 == "short"
    result3 = truncate("hello world", 5)
    assert "..." in result3
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["truncate.py"],
)

str05 = (
    "gen_str05",
    "HTML 清理器放行危险标签",
    """# Issue

The HTML sanitizer allows `<script>` and `<iframe>` tags through,
creating a security risk.

**Expected:** Strip or escape `<script>`, `<iframe>`, `onclick`, etc.
**Bug:** Only removes `<` and `>` characters.

Use a proper allowlist of safe tags.
""",
    {
        "sanitize.py": """
import re

def sanitize_html(text):
    text = text.replace("<", "&lt;")
    text = text.replace(">", "&gt;")
    return text
""",
        "smoke_test.py": """
from sanitize import sanitize_html


def main():
    result = sanitize_html("<b>bold</b>")
    assert "&lt;b&gt;" in result
    assert "&gt;" in result
    result2 = sanitize_html("<script>alert(1)</script>")
    assert "&lt;script&gt;" in result2 or "script" not in result2
    result3 = sanitize_html("<p onclick='x()'>text</p>")
    assert "onclick" not in result3.lower(), "must strip event handlers"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["sanitize.py"],
)

# ─── Math & Stats domain (5 tasks) ────────────────────────────────────────

math01 = (
    "gen_math01",
    "平均值除数为空列表",
    """# Issue

The `average` function crashes with ZeroDivisionError when called
with an empty list.

**Expected:** Return 0 for empty list.
**Bug:** `sum(items) / len(items)` raises ZeroDivisionError.

Add a guard: if the list is empty, return 0.
""",
    {
        "stats.py": """
def average(items):
    return sum(items) / len(items)


def normalize(items):
    avg = average(items)
    if avg == 0:
        return items[:]
    return [x / avg for x in items]
""",
        "smoke_test.py": """
from stats import average, normalize


def main():
    assert average([1, 2, 3]) == 2.0
    assert average([]) == 0, "empty list should return 0"
    assert average([5]) == 5.0
    result = normalize([2, 4, 6])
    assert abs(result[1] - 1.0) < 0.001
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["stats.py"],
)

math02 = (
    "gen_math02",
    "百分位计算索引越界",
    """# Issue

The percentile function throws IndexError when the percentile value
of 100 maps to an index equal to `len(items)`.

**Expected:** For p=100, return the last item.
**Bug:** `items[idx]` where `idx == len(items)` is out of bounds.

Clamp the index to `len(items) - 1`.
""",
    {
        "percentile.py": """
def percentile(items, p):
    if not items:
        return None
    sorted_items = sorted(items)
    idx = int(len(sorted_items) * p / 100)
    return sorted_items[idx]


def median(items):
    return percentile(items, 50)


def quartiles(items):
    return {
        "q1": percentile(items, 25),
        "q2": percentile(items, 50),
        "q3": percentile(items, 75),
    }
""",
        "smoke_test.py": """
from percentile import median, percentile, quartiles


def main():
    items = [10, 20, 30, 40]
    assert percentile(items, 0) == 10
    assert percentile(items, 100) == 40, "p=100 should return last item"
    assert median([1, 2, 3]) == 2
    assert quartiles([1, 2, 3, 4])["q3"] == 4
    assert percentile([], 50) is None
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["percentile.py"],
)

math03 = (
    "gen_math03",
    "加权分数忽略权重为零",
    """# Issue

The weighted score function throws a division by zero when all
weights sum to zero.

**Expected:** If total weight is zero, return 0.
**Bug:** `sum(values[i] * weights[i]) / total_weight` where `total_weight` is 0.

Add a zero-weight guard.
""",
    {
        "weighted.py": """
def weighted_score(values, weights):
    total = 0
    for v, w in zip(values, weights):
        total += v * w
    return total / sum(weights)
""",
        "smoke_test.py": """
from weighted import weighted_score


def main():
    assert weighted_score([10, 20], [1, 0]) == 10.0
    assert weighted_score([10, 20], [1, 1]) == 15.0
    assert weighted_score([10, 20], [0, 0]) == 0, "zero weight should return 0"
    assert weighted_score([5], [1]) == 5.0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["weighted.py"],
)

math04 = (
    "gen_math04",
    "四舍五入使用错误位数",
    """# Issue

The rounding function rounds to 4 decimal places instead of 2.

**Expected:** `round_price` should return value rounded to 2 decimal places.
**Bug:** `round(value, 4)` rounds to 4 decimals.

Change the precision argument to 2.
""",
    {
        "pricing.py": """
def round_price(value):
    return round(value, 4)


def format_currency(value):
    rounded = round_price(value)
    return f"${rounded:.2f}"
""",
        "smoke_test.py": """
from pricing import format_currency, round_price


def main():
    assert round_price(10.4567) == 10.46, f"got {round_price(10.4567)}"
    assert round_price(1.999) == 2.0
    assert format_currency(5.6789) == "$5.68"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["pricing.py"],
)

math05 = (
    "gen_math05",
    "百分比计算精度丢失",
    """# Issue

The `percentage` function uses integer floor division, so fractions
less than 1% (e.g., 1/1000) return 0 instead of 0.1%.

**Expected:** `(part * 100) / total` using float division.
**Bug:** `(part * 100) // total` uses integer floor division.

Change `//` to `/` to preserve fractional results.
""",
    {
        "percent.py": """def percentage(part, total):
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

# ─── Search domain (5 tasks) ──────────────────────────────────────────────

search01 = (
    "gen_search01",
    "关键字搜索大小写敏感",
    """# Issue

The search function does not find items when the case doesn't match
the query.

**Expected:** Search should be case-insensitive.
**Bug:** `query in item[name]` compares literally.

Normalize both sides to lowercase before comparing.
""",
    {
        "search.py": """
def search(items, query, field="name"):
    results = []
    for item in items:
        if query in item.get(field, ""):
            results.append(item)
    return results
""",
        "smoke_test.py": """
from search import search


def main():
    items = [
        {"name": "Apple"},
        {"name": "Banana"},
        {"name": "Cherry"},
    ]
    result = search(items, "apple")
    assert len(result) == 1, "case insensitive search"
    assert result[0]["name"] == "Apple"
    result2 = search(items, "BANANA")
    assert len(result2) == 1
    result3 = search(items, "zzz")
    assert len(result3) == 0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["search.py"],
)

search02 = (
    "gen_search02",
    "模糊匹配阈值比较错误",
    """# Issue

The fuzzy match function rejects strings that meet the similarity
threshold because it uses `>` instead of `>=`.

**Expected:** Strings at exactly the threshold should be accepted.
**Bug:** If similarity == threshold, it's rejected.

Change `>` to `>=` in the comparison.
""",
    {
        "fuzzy.py": """
def similarity(a, b):
    if not a or not b:
        return 0.0
    a, b = a.lower(), b.lower()
    matches = sum(1 for ca, cb in zip(a, b) if ca == cb)
    return matches / max(len(a), len(b))


def fuzzy_match(query, target, threshold=0.6):
    return similarity(query, target) > threshold
""",
        "smoke_test.py": """
from fuzzy import fuzzy_match, similarity


def main():
    assert fuzzy_match("hello", "hello", 0.6) is True
    assert fuzzy_match("hello", "hxllo", 0.6) is True, "4/5 = 0.8 >= 0.6"
    assert fuzzy_match("abc", "def", 0.6) is False
    assert fuzzy_match("", "hello", 0.6) is False
    assert fuzzy_match("test", "test", 1.0) is True, "exact threshold should match"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["fuzzy.py"],
)

search03 = (
    "gen_search03",
    "筛选条件组合错误",
    """# Issue

When multiple filter criteria are specified, the result includes items
matching ANY criterion instead of ALL criteria.

**Expected:** Items must pass ALL active filters.
**Bug:** Each criterion adds to the result set (union instead of intersection).

Change the logic to filter iteratively.
""",
    {
        "filter.py": """
def filter_items(items, criteria):
    if not criteria:
        return items[:]
    result = []
    for item in items:
        for key, expected in criteria.items():
            if item.get(key) == expected:
                result.append(item)
                break
    return result
""",
        "smoke_test.py": """
from filter import filter_items


def main():
    items = [
        {"color": "red", "size": "M"},
        {"color": "red", "size": "L"},
        {"color": "blue", "size": "M"},
    ]
    result = filter_items(items, {"color": "red", "size": "M"})
    assert len(result) == 1, "only red-M should match all criteria"
    assert result[0]["color"] == "red" and result[0]["size"] == "M"
    result2 = filter_items(items, {"color": "blue"})
    assert len(result2) == 1
    result3 = filter_items(items, {})
    assert len(result3) == 3
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["filter.py"],
)

search04 = (
    "gen_search04",
    "数值范围过滤边界错误",
    """# Issue

The range filter uses `min < value < max` (exclusive) instead of
`min <= value <= max` (inclusive).

**Expected:** Values equal to min or max should be included.
**Bug:** Strict inequalities exclude boundary values.

Change `<` to `<=` on both sides.
""",
    {
        "range_filter.py": """
def in_range(value, min_val, max_val):
    return min_val < value < max_val


def filter_by_range(items, key_fn, min_val, max_val):
    return [item for item in items if in_range(key_fn(item), min_val, max_val)]
""",
        "smoke_test.py": """
from range_filter import filter_by_range, in_range


def main():
    assert in_range(5, 1, 10) is True
    assert in_range(1, 1, 10) is True, "min inclusive"
    assert in_range(10, 1, 10) is True, "max inclusive"
    assert in_range(0, 1, 10) is False
    assert in_range(11, 1, 10) is False
    items = [1, 5, 10, 15]
    result = filter_by_range(items, lambda x: x, 1, 10)
    assert len(result) == 3, "should include 1, 5, 10"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["range_filter.py"],
)

search05 = (
    "gen_search05",
    "布尔搜索忽略 NOT 操作符",
    """# Issue

The boolean search parser treats `NOT` as a regular word instead of
as a negation operator.

**Expected:** Items matching the negated term should be excluded.
**Bug:** "NOT term" includes items containing "term".

Parse NOT as a prefix operator that negates the next term.
""",
    {
        "bool_search.py": """
def boolean_search(items, query, field="name"):
    terms = query.split()
    results = list(items)
    for term in terms:
        term_lower = term.lower()
        results = [
            item for item in results
            if term_lower in item.get(field, "").lower()
        ]
    return results
""",
        "smoke_test.py": """
from bool_search import boolean_search


def main():
    items = [
        {"name": "apple pie"},
        {"name": "apple juice"},
        {"name": "banana bread"},
    ]
    result = boolean_search(items, "apple")
    assert len(result) == 2
    result2 = boolean_search(items, "apple NOT juice")
    assert len(result2) == 1, "NOT should exclude juice"
    assert result2[0]["name"] == "apple pie"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["bool_search.py"],
)

# ─── Config domain (5 tasks) ──────────────────────────────────────────────

conf01 = (
    "gen_conf01",
    "环境变量读取不分隔符",
    """# Issue

The config loader uses `.` as a key separator in env var names,
but environment variables cannot contain dots on some systems.

**Expected:** Support both `__` (double underscore) and `.` as separators.
**Bug:** Only splits on `.`.

Also split on `__` before trying dot notation.
""",
    {
        "env_loader.py": """
import os


def from_env(prefix="MYAPP_"):
    config = {}
    for key, value in os.environ.items():
        if key.startswith(prefix):
            rest = key[len(prefix):].lower()
            parts = rest.split(".")
            target = config
            for part in parts[:-1]:
                if part not in target:
                    target[part] = {}
                target = target[part]
            target[parts[-1]] = value
    return config
""",
        "smoke_test.py": """
import os
from env_loader import from_env


def main():
    os.environ["MYAPP_DB__HOST"] = "localhost"
    os.environ["MYAPP_DB__PORT"] = "5432"
    os.environ["MYAPP_DEBUG"] = "true"
    config = from_env("MYAPP_")
    assert config.get("db", {}).get("host") == "localhost", "should parse __ as nesting"
    assert config.get("db", {}).get("port") == "5432"
    assert config.get("debug") == "true"
    del os.environ["MYAPP_DB__HOST"]
    del os.environ["MYAPP_DB__PORT"]
    del os.environ["MYAPP_DEBUG"]
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["env_loader.py"],
)

conf02 = (
    "gen_conf02",
    "配置合并覆盖深层字段",
    """# Issue

The config merge function replaces entire nested dicts instead of
deep-merging them.

**Expected:** Nested keys should merge recursively, not replace.
**Bug:** `config[key] = override[key]` replaces the whole subtree.

Change to recursive merge for dict values.
""",
    {
        "config_merge.py": """
def merge_config(base, override):
    result = dict(base)
    for key, value in override.items():
        result[key] = value
    return result
""",
        "smoke_test.py": """
from config_merge import merge_config


def main():
    base = {"db": {"host": "localhost", "port": 5432}, "debug": False}
    override = {"db": {"port": 8080}, "debug": True}
    merged = merge_config(base, override)
    assert merged["debug"] is True
    assert merged["db"]["host"] == "localhost", "should preserve base host"
    assert merged["db"]["port"] == 8080
    base2 = {"a": {"b": {"c": 1}}}
    override2 = {"a": {"b": {"d": 2}}}
    merged2 = merge_config(base2, override2)
    assert merged2["a"]["b"].get("c") == 1, "deep nested merge"
    assert merged2["a"]["b"].get("d") == 2
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["config_merge.py"],
)

conf03 = (
    "gen_conf03",
    "标志解析器处理否定错误",
    """# Issue

The flag parser treats `--no-flag` as a separate flag instead of
setting `flag` to `False`.

**Expected:** `--no-debug` sets `debug = False`.
**Bug:** Creates `no_debug = True`.

Strip the `no-` prefix and set the original key to False.
""",
    {
        "flag_parser.py": """
def parse_flags(args):
    config = {}
    for arg in args:
        if arg.startswith("--"):
            key = arg[2:].replace("-", "_")
            config[key] = True
    return config
""",
        "smoke_test.py": """
from flag_parser import parse_flags


def main():
    args = ["--verbose", "--no-debug", "--port=8080"]
    config = parse_flags(args)
    assert config.get("verbose") is True
    assert config.get("debug") is False, "--no-debug should set debug=False"
    assert config.get("no_debug") is False or config.get("no_debug") is None
    args2 = ["--no-cache"]
    config2 = parse_flags(args2)
    assert config2.get("cache") is False
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["flag_parser.py"],
)

conf04 = (
    "gen_conf04",
    "配置加载忽略默认值",
    """# Issue

The configuration reader returns `None` when a key is not present,
instead of falling back to a provided default value.

**Expected:** Return the default value when key is missing.
**Bug:** `config[key]` raises KeyError when key is missing.

Use `config.get(key, default)` instead of `config[key]`.
""",
    {
        "config_reader.py": """
config = {
    "host": "0.0.0.0",
    "port": 8080,
}


def get(key, default=None):
    return config[key]
""",
        "smoke_test.py": """
from config_reader import get


def main():
    assert get("host") == "0.0.0.0"
    assert get("port") == 8080
    assert get("missing") is None, "missing key should return default None"
    assert get("timeout", 30) == 30, "should return provided default"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["config_reader.py"],
)

conf05 = (
    "gen_conf05",
    "路径解析未标准化分隔符",
    """# Issue

The `normalize_path` function returns the path unchanged instead of
normalizing backslashes and mixed separators.

**Expected:** `"foo\\bar/baz"` -> `"foo/bar/baz"`.
**Bug:** The function is a no-op, returning `path` without any changes.

Implement separator normalization by replacing backslashes with `/`.
""",
    {
        "path_resolver.py": """import os


def resolve_path(base, *parts):
    return os.path.join(base, *parts)


def normalize_path(path):
    return path
""",
        "smoke_test.py": """
from path_resolver import normalize_path, resolve_path


def main():
    result = resolve_path("/base", "sub", "file.txt")
    assert result == "/base/sub/file.txt" or result.replace("\\\\", "/") == "/base/sub/file.txt"
    result2 = normalize_path("foo\\\\bar/baz")
    assert result2 == "foo/bar/baz", "should normalize backslashes"
    result3 = normalize_path("a/b/c")
    assert result3 == "a/b/c"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["path_resolver.py"],
)

# ─── Format Conversion domain (5 tasks) ───────────────────────────────────

conv01 = (
    "gen_conv01",
    "JSON 序列化丢失 None 值",
    """# Issue

The JSON serializer drops keys with `None` values instead of
serializing them as `null`.

**Expected:** `None` values should become JSON `null`.
**Bug:** Filtered out by `if value` check.

Change `if value` to `if value is not None`.
""",
    {
        "json_serializer.py": """
def to_json(data):
    items = []
    for key, value in data.items():
        if value:
            items.append(f'"{key}": {json_repr(value)}')
    return "{" + ", ".join(items) + "}"


def json_repr(value):
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    return str(value)
""",
        "smoke_test.py": """
from json_serializer import to_json


def main():
    result = to_json({"a": 1, "b": None, "c": "hello"})
    assert '"a": 1' in result
    assert '"b": null' in result, f"None should be null, got: {result}"
    assert '"c": "hello"' in result
    result2 = to_json({"x": 0, "y": False})
    assert '"x": 0' in result2
    assert '"y": false' in result2
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["json_serializer.py"],
)

conv02 = (
    "gen_conv02",
    "CSV 写入器不转义特殊字符",
    """# Issue

The CSV writer does not quote fields containing commas or newlines,
producing malformed CSV.

**Expected:** Fields with commas, quotes, or newlines should be
double-quoted, and internal quotes should be escaped.
**Bug:** Direct concatenation with commas.

Add proper CSV quoting.
""",
    {
        "csv_writer.py": """
def to_csv_row(values):
    return ",".join(str(v) for v in values)


def to_csv(rows, header=None):
    lines = []
    if header:
        lines.append(to_csv_row(header))
    for row in rows:
        lines.append(to_csv_row(row))
    return "\\n".join(lines)
""",
        "smoke_test.py": """
from csv_writer import to_csv, to_csv_row


def main():
    row = to_csv_row(["a", "b, c", "d"])
    assert ',"b, c"' in row or '"b, c"' in row, f"commas should be quoted: {row}"
    data = [["1", "hello, world", "3"], ["4", "5", "6"]]
    out = to_csv(data, header=["id", "desc", "val"])
    lines = out.split("\\n")
    assert len(lines) == 3
    assert "hello, world" in lines[1]
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["csv_writer.py"],
)

conv03 = (
    "gen_conv03",
    "XML 转义漏掉引号",
    """# Issue

The XML escape function escapes `<` and `>` but does not escape
double quotes, producing invalid XML when attribute values contain `"`.

**Expected:** `"` should become `&quot;`.
**Bug:** Quotes pass through unescaped.

Add `"` to the escape mapping.
""",
    {
        "xml_escape.py": """
ESCAPE = {
    "<": "&lt;",
    ">": "&gt;",
    "&": "&amp;",
}


def escape_xml(text):
    result = text
    for char, escaped in ESCAPE.items():
        result = result.replace(char, escaped)
    return result


def make_element(tag, text=None, attrs=None):
    parts = [f"<{tag}"]
    if attrs:
        for k, v in attrs.items():
            parts.append(f' {k}="{escape_xml(str(v))}"')
    if text is not None:
        parts.append(f">{escape_xml(str(text))}</{tag}>")
    else:
        parts.append("/>")
    return "".join(parts)
""",
        "smoke_test.py": """
from xml_escape import escape_xml, make_element


def main():
    assert escape_xml("<hello>") == "&lt;hello&gt;"
    result = make_element("div", attrs={"class": 'a"b'})
    assert "&quot;" in result, f"quotes should be escaped: {result}"
    result2 = make_element("br")
    assert "<br/>" in result2
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["xml_escape.py"],
)

conv04 = (
    "gen_conv04",
    "Markdown 渲染器不对齐表格",
    """# Issue

The `enumerate_items` function formats an enumerated list starting from
index 0 instead of 1.

**Expected:** First item should be "1. ...".
**Bug:** `enumerate(items)` starts at 0, producing "0. ...".

Pass `start=1` to `enumerate()` so numbering starts at 1.
""",
    {
        "markdown_table.py": """def enumerate_items(items):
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
    },
    ["markdown_table.py"],
)

conv05 = (
    "gen_conv05",
    "日期格式化器时区错误",
    """# Issue

The date formatter always uses UTC but does not properly convert
timezone-aware datetime objects.

**Expected:** Convert to UTC before formatting, regardless of input timezone.
**Bug:** Uses `.astimezone(None)` which returns local time.

Use `.astimezone(datetime.timezone.utc)` explicitly.
""",
    {
        "date_formatter.py": """
from datetime import datetime, timezone


def format_iso(dt):
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(None).strftime("%Y-%m-%dT%H:%M:%SZ")


def format_date(dt):
    return format_iso(dt)[:10]
""",
        "smoke_test.py": """
from datetime import datetime, timezone, timedelta
from date_formatter import format_date, format_iso


def main():
    dt = datetime(2025, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    assert format_iso(dt) == "2025-06-01T12:00:00Z"
    dt_ny = datetime(2025, 6, 1, 8, 0, 0, tzinfo=timezone(timedelta(hours=-4)))
    result = format_iso(dt_ny)
    assert result == "2025-06-01T12:00:00Z", f"NY 8AM should be UTC 12PM, got {result}"
    assert format_date(dt_ny) == "2025-06-01"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["date_formatter.py"],
)

# ─── API domain (5 tasks) ─────────────────────────────────────────────────

api01 = (
    "gen_api01",
    "请求构建器双重编码查询参数",
    """# Issue

The URL builder concatenates query parameter values without URL-encoding them,
so values containing spaces or special characters produce malformed URLs.

**Expected:** Special chars like spaces should be percent-encoded.
**Bug:** `f"{k}={v}"` with `v` containing spaces or `&` creates broken URLs.

Use `urllib.parse.urlencode()` to properly encode all parameter values.
""",
    {
        "request_builder.py": """def build_url(base_url, params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    sep = "&" if "?" in base_url else "?"
    return f"{base_url}{sep}{query}"
""",
        "smoke_test.py": """
from request_builder import build_url


def main():
    url = build_url("http://example.com/api", {"q": "hello world", "page": "1"})
    assert "hello%20world" in url or "hello+world" in url
    assert "%2520" not in url, "must not double-encode spaces"
    url2 = build_url("http://example.com/search?q=test", {"page": "2"})
    assert "q=test" in url2
    assert "page=2" in url2
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["request_builder.py"],
)

api02 = (
    "gen_api02",
    "响应格式化器缺失状态码",
    """# Issue

The response formatter returns a body without setting the HTTP
status line, so all responses look like 200 OK even when there's
an error.

**Expected:** Error responses should have a `Status: XXX` header.
**Bug:** No status line added to response.

Add `HTTP/1.1 {status_code} {reason}` as the first line.
""",
    {
        "response.py": """
STATUS_CODES = {
    200: "OK",
    400: "Bad Request",
    404: "Not Found",
    500: "Internal Server Error",
}


def make_response(data, status_code=200):
    body = json_dumps(data)
    headers = [f"Content-Length: {len(body)}"]
    return "\\r\\n".join(headers) + "\\r\\n\\r\\n" + body


def json_dumps(data):
    import json
    return json.dumps(data)
""",
        "smoke_test.py": """
from response import make_response


def main():
    resp = make_response({"error": "not found"}, 404)
    assert "404" in resp or "Not Found" in resp, f"status code missing: {resp}"
    resp2 = make_response({"ok": True}, 200)
    assert "200" in resp2 or "OK" in resp2, f"200 status: {resp2}"
    resp3 = make_response({"error": "bad"}, 400)
    assert "400" in resp3 or "Bad Request" in resp3
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["response.py"],
)

api03 = (
    "gen_api03",
    "错误处理器丢失原始异常信息",
    """# Issue

The error handler catches all exceptions and returns a generic
message, discarding the original error details.

**Expected:** Include the exception message in the error response.
**Bug:** Returns only `"An error occurred"` without details.

Concatenate the exception message into the response body.
""",
    {
        "error_handler.py": """
def safe_execute(fn, *args, **kwargs):
    try:
        return {"ok": True, "result": fn(*args, **kwargs)}
    except Exception:
        return {"ok": False, "error": "An error occurred"}
""",
        "smoke_test.py": """
from error_handler import safe_execute


def main():
    def add(a, b):
        return a + b
    result = safe_execute(add, 2, 3)
    assert result["ok"] is True
    assert result["result"] == 5
    def crash():
        raise ValueError("invalid value")
    result2 = safe_execute(crash)
    assert result2["ok"] is False
    assert "invalid value" in result2.get("error", ""), "original error must be included"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["error_handler.py"],
)

api04 = (
    "gen_api04",
    "分页链接计算器前后页混乱",
    """# Issue

The pagination link generator swaps "next" and "prev" URLs when
on the first or last page.

**Expected:** On page 1, `prev` should be None. On the last page,
`next` should be None.
**Bug:** prev points to next page and vice versa.

Fix the direction of prev/next calculation.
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
    info = pagination_info(100, 1, 20)
    assert "next" in info["links"], "page 1 should have next"
    assert "prev" not in info["links"], "page 1 should NOT have prev"
    info2 = pagination_info(100, 5, 20)
    assert "prev" in info2["links"]
    assert "next" in info2["links"]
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

api05 = (
    "gen_api05",
    "内容协商优先顺序错误",
    """# Issue

The content negotiation function returns the first format the client
accepts but ignores the quality factor (q-value), so `text/html`
with q=0.1 is preferred over `application/json` with q=1.0.

**Expected:** Pick the format with the highest q-value.
**Bug:** Returns the first match regardless of quality.

Sort by q-value descending before picking.
""",
    {
        "negotiate.py": """
import re


def parse_accept(header):
    types = header.split(",")
    result = []
    for t in types:
        t = t.strip()
        q = 1.0
        if ";" in t:
            t, qpart = t.split(";", 1)
            m = re.search(r"q=([0-9.]+)", qpart)
            if m:
                q = float(m.group(1))
        result.append((t.strip(), q))
    return result


def negotiate(accept_header, available):
    parsed = parse_accept(accept_header)
    for content_type, q in parsed:
        if content_type in available:
            return content_type
    return available[0] if available else None
""",
        "smoke_test.py": """
from negotiate import negotiate, parse_accept


def main():
    avail = ["application/json", "text/html", "text/plain"]
    result = negotiate("text/html;q=0.1, application/json;q=1.0", avail)
    assert result == "application/json", f"should pick json with higher q, got {result}"
    result2 = negotiate("text/html;q=0.5, text/plain;q=0.8", avail)
    assert result2 == "text/plain", "should honor q-value"
    result3 = negotiate("application/xml", avail)
    assert result3 == "application/json", "first available fallback"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
""",
    },
    ["negotiate.py"],
)


ALL_TASKS = [
    auth01,
    auth02,
    auth03,
    auth04,
    auth05,
    bill01,
    bill02,
    bill03,
    bill04,
    bill05,
    valid01,
    valid02,
    valid03,
    valid04,
    valid05,
    data01,
    data02,
    data03,
    data04,
    data05,
    str01,
    str02,
    str03,
    str04,
    str05,
    math01,
    math02,
    math03,
    math04,
    math05,
    search01,
    search02,
    search03,
    search04,
    search05,
    conf01,
    conf02,
    conf03,
    conf04,
    conf05,
    conv01,
    conv02,
    conv03,
    conv04,
    conv05,
    api01,
    api02,
    api03,
    api04,
    api05,
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=50)
    args = parser.parse_args()

    SUITE_DIR.mkdir(parents=True, exist_ok=True)

    seed = 42
    rng = random.Random(seed)
    selected = ALL_TASKS[:args.count]

    # optional shuffle for variety but deterministic
    shuffled = list(selected)
    rng.shuffle(shuffled)

    for task_id, title, issue_text, files_dict, patch_paths in shuffled:
        write_task(task_id, title, issue_text, files_dict, patch_paths)
        print(f"  Created {task_id}")

    print(f"\nDone: {len(shuffled)} tasks generated under {SUITE_DIR}")


if __name__ == "__main__":
    main()
