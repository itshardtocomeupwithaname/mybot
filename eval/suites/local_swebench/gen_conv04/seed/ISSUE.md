# Issue

The `enumerate_items` function formats an enumerated list starting from
index 0 instead of 1.

**Expected:** First item should be "1. ...".
**Bug:** `enumerate(items)` starts at 0, producing "0. ...".

Pass `start=1` to `enumerate()` so numbering starts at 1.
