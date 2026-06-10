# Issue

The pagination link generator swaps "next" and "prev" URLs when
on the first or last page.

**Expected:** On page 1, `prev` should be None. On the last page,
`next` should be None.
**Bug:** prev points to next page and vice versa.

Fix the direction of prev/next calculation.
