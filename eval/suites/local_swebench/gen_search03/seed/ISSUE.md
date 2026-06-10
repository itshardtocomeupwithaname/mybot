# Issue

When multiple filter criteria are specified, the result includes items
matching ANY criterion instead of ALL criteria.

**Expected:** Items must pass ALL active filters.
**Bug:** Each criterion adds to the result set (union instead of intersection).

Change the logic to filter iteratively.
