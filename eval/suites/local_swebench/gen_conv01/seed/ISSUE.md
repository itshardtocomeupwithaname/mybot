# Issue

The JSON serializer drops keys with `None` values instead of
serializing them as `null`.

**Expected:** `None` values should become JSON `null`.
**Bug:** Filtered out by `if value` check.

Change `if value` to `if value is not None`.
