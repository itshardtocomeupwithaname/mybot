# Issue

The simple template engine does not escape HTML special characters
in variable values, leading to XSS vulnerabilities.

**Expected:** Replace `&`, `<`, `>`, `"`, `'` with HTML entities.
**Bug:** Direct string substitution without escaping.

Add HTML escaping before substitution.
