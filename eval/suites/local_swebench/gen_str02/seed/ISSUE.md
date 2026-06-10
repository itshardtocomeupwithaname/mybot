# Issue

The simple CSV parser splits every comma, including those inside
double-quoted fields.

**Expected:** Commas inside double quotes should not be treated as delimiters.
**Bug:** `line.split(",")` splits everything.

Write a proper parser that respects quoted fields.
