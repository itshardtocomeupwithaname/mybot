# Issue

The search function does not find items when the case doesn't match
the query.

**Expected:** Search should be case-insensitive.
**Bug:** `query in item[name]` compares literally.

Normalize both sides to lowercase before comparing.
