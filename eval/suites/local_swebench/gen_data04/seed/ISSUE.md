# Issue

The `top_k` function returns fewer than k items when there are
ties at the boundary, because it strictly requires > threshold.

**Expected:** When ties exist, include them (up to k + ties).
**Bug:** Filters with `> threshold` so ties are excluded.

Change `>` to `>=` for the cutoff comparison.
