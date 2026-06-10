# Issue

The `average` function crashes with ZeroDivisionError when called
with an empty list.

**Expected:** Return 0 for empty list.
**Bug:** `sum(items) / len(items)` raises ZeroDivisionError.

Add a guard: if the list is empty, return 0.
