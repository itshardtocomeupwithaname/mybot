# Issue

The age validation function accepts negative ages and zero.

**Expected:** Valid age must be between 1 and 150 inclusive.
**Bug:** `age >= 0` allows zero and negative values.

Change the lower bound to `age >= 1`.
