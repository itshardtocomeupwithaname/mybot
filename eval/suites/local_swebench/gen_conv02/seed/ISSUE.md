# Issue

The CSV writer does not quote fields containing commas or newlines,
producing malformed CSV.

**Expected:** Fields with commas, quotes, or newlines should be
double-quoted, and internal quotes should be escaped.
**Bug:** Direct concatenation with commas.

Add proper CSV quoting.
