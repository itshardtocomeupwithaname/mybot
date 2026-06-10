# Issue

The email validator rejects addresses where the domain part has more than one
dot, such as `user@sub.example.com`.

**Expected:** Domains with any number of dot-separated levels are valid.
**Bug:** `domain.count(".") > 1` rejects multi-level domains.

Change the check to `domain.count(".") >= 1` so all proper domains are accepted.
