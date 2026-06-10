# Issue

The rounding function rounds to 4 decimal places instead of 2.

**Expected:** `round_price` should return value rounded to 2 decimal places.
**Bug:** `round(value, 4)` rounds to 4 decimals.

Change the precision argument to 2.
