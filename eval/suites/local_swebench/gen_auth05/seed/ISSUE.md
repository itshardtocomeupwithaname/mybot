# Issue

The registration endpoint accepts empty passwords, creating accounts
with no security.

**Expected:** Reject passwords shorter than 8 characters or blank.
**Bug:** No password length validation.

Add a guard to reject empty or too-short passwords.
