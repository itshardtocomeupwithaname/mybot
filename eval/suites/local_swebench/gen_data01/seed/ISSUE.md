# Issue

The deduplication function removes duplicates but does not preserve
the original order of first occurrences.

**Expected:** Return unique items in order of first appearance.
**Bug:** Uses `set()` which does not preserve order.

Use `dict.fromkeys()` or an ordered set pattern.
