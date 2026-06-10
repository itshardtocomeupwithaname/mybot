# Issue

The billing calculation crashes when a line item does not include
the `discount` field, because it tries to call `float()` on None
from `.get()` default.

**Expected:** Missing fields should default to 0.0.
**Bug:** `line.get("discount")` returns None when missing,
and `float(None)` raises TypeError.

Add a default value of `0` to the `.get()` call.
