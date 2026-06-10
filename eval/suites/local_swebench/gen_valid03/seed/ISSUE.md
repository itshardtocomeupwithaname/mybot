# Issue

The date range check uses strict inequality on both ends,
so dates equal to the boundary are incorrectly rejected.

**Expected:** `start <= date <= end` inclusive.
**Bug:** `start < date < end` exclusive.

Change `<` to `<=` for both comparisons.
