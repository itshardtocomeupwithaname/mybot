# Issue

The role-based access check grants access when it should deny.
The `can_access` function uses `or` instead of `and`, so a user with
either the wrong role OR being unauthenticated can still get access.

**Expected:** Both conditions must be satisfied: user must be authenticated
AND have the required role.
**Bug:** `if authed or is_admin:` should be `if authed and is_admin:`.

Fix the boolean operator.
