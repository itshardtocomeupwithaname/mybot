# Issue

The `get_user` function fails to authenticate users because it strips the wrong
number of characters from the `Bearer ` prefix when extracting the token.

**Expected:** `header[7:]` strips the full 7-char prefix ("Bearer ").
**Bug:** `header[6:]` strips only "Bearer" (6 chars), leaving a leading space
before the token so the lookup never matches.

Fix the slice index so tokens are extracted without the leading space.
