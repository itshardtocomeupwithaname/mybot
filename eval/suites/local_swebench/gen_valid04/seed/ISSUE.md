# Issue

The password strength checker does not require special characters,
so "Password1" passes despite lacking a special character.

**Expected:** At least one special character from `!@#$%^&*`.
**Bug:** No special character check.

Add a regex or any() check for special characters.
