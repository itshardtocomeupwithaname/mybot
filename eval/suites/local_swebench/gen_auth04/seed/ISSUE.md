# Issue

The email deduplication check rejects "User@Example.com" when "user@example.com"
is already registered, but they are the same email address.

**Expected:** Email comparison should be case-insensitive.
**Bug:** Direct string comparison `email in existing` without normalization.

Normalize both sides to lowercase before comparing.
