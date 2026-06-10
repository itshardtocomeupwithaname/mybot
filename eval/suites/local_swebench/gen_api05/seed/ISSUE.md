# Issue

The content negotiation function returns the first format the client
accepts but ignores the quality factor (q-value), so `text/html`
with q=0.1 is preferred over `application/json` with q=1.0.

**Expected:** Pick the format with the highest q-value.
**Bug:** Returns the first match regardless of quality.

Sort by q-value descending before picking.
