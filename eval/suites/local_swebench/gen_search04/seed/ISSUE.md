# Issue

The range filter uses `min < value < max` (exclusive) instead of
`min <= value <= max` (inclusive).

**Expected:** Values equal to min or max should be included.
**Bug:** Strict inequalities exclude boundary values.

Change `<` to `<=` on both sides.
