# Issue

The filter function rejects items that should pass because it
uses `or` instead of `and` for multiple filter criteria.

**Expected:** Items pass only when ALL criteria match.
**Bug:** `or` means items pass if ANY criterion matches.

Change `or` to `and` in the filter logic.
