# Issue

Invoice totals retain floating-point noise instead of rounding to 2 decimals.

**Expected:** invoice_total rounds to 2 decimal places.
**Bug:** No rounding applied to the final total.

Apply `round(total, 2)` before returning.
