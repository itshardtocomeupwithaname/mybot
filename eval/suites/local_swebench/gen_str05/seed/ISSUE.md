# Issue

The HTML sanitizer allows `<script>` and `<iframe>` tags through,
creating a security risk.

**Expected:** Strip or escape `<script>`, `<iframe>`, `onclick`, etc.
**Bug:** Only removes `<` and `>` characters.

Use a proper allowlist of safe tags.
