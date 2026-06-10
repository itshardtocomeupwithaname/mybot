# Issue

The pagination helper calculates one fewer page than needed when
the total is not evenly divisible by page size.

**Expected:** ceil(total / page_size) pages.
**Bug:** Integer division rounds down with no remainder handling.

Add a check: if total % page_size != 0, add one extra page.
