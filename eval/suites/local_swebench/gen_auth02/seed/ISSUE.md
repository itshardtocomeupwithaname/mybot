# Issue

The user profile service crashes when a database lookup returns `None`.
The `get_profile` function calls `user["name"]` without checking if
`user` is None first.

**Expected:** If user is not found, return an error dict with `"error": "not_found"`
instead of crashing.
**Bug:** `return user["name"]` crashes when `user` is None.

Add a None guard before accessing user fields.
