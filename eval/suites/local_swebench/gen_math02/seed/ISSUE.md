# Issue

The percentile function throws IndexError when the percentile value
of 100 maps to an index equal to `len(items)`.

**Expected:** For p=100, return the last item.
**Bug:** `items[idx]` where `idx == len(items)` is out of bounds.

Clamp the index to `len(items) - 1`.
