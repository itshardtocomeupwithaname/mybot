# Issue

The `percentage` function uses integer floor division, so fractions
less than 1% (e.g., 1/1000) return 0 instead of 0.1%.

**Expected:** `(part * 100) / total` using float division.
**Bug:** `(part * 100) // total` uses integer floor division.

Change `//` to `/` to preserve fractional results.
