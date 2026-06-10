# Issue

The `normalize_path` function returns the path unchanged instead of
normalizing backslashes and mixed separators.

**Expected:** `"foo\bar/baz"` -> `"foo/bar/baz"`.
**Bug:** The function is a no-op, returning `path` without any changes.

Implement separator normalization by replacing backslashes with `/`.
