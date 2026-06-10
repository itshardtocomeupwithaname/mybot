# Issue

The `group_by` function silently drops items whose key function returns None.

**Expected:** Items with None key should be grouped under key None.
**Bug:** `if k is not None:` skips items with a None key, losing that data.

Remove the `k is not None` guard so all items are included in the groups.
