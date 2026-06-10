# Issue

The fuzzy match function rejects strings that meet the similarity
threshold because it uses `>` instead of `>=`.

**Expected:** Strings at exactly the threshold should be accepted.
**Bug:** If similarity == threshold, it's rejected.

Change `>` to `>=` in the comparison.
