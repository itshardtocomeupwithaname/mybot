# Issue

The weighted score function throws a division by zero when all
weights sum to zero.

**Expected:** If total weight is zero, return 0.
**Bug:** `sum(values[i] * weights[i]) / total_weight` where `total_weight` is 0.

Add a zero-weight guard.
