# Issue

The XML escape function escapes `<` and `>` but does not escape
double quotes, producing invalid XML when attribute values contain `"`.

**Expected:** `"` should become `&quot;`.
**Bug:** Quotes pass through unescaped.

Add `"` to the escape mapping.
