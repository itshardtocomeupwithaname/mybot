# Issue

Refund lines use negative quantities to indicate returns, but the
`line_total` function applies `abs()` to quantity, losing the sign.

**Expected:** Negative quantity should produce a negative line total.
**Bug:** `abs(line.get("quantity", 0))` removes the negative sign.

Remove the abs() call so negative quantities reduce the total.
