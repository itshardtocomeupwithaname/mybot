# Issue

The URL builder concatenates query parameter values without URL-encoding them,
so values containing spaces or special characters produce malformed URLs.

**Expected:** Special chars like spaces should be percent-encoded.
**Bug:** `f"{k}={v}"` with `v` containing spaces or `&` creates broken URLs.

Use `urllib.parse.urlencode()` to properly encode all parameter values.
