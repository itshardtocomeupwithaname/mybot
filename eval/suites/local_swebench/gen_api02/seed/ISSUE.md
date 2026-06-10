# Issue

The response formatter returns a body without setting the HTTP
status line, so all responses look like 200 OK even when there's
an error.

**Expected:** Error responses should have a `Status: XXX` header.
**Bug:** No status line added to response.

Add `HTTP/1.1 {status_code} {reason}` as the first line.
