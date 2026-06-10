# Issue

The error handler catches all exceptions and returns a generic
message, discarding the original error details.

**Expected:** Include the exception message in the error response.
**Bug:** Returns only `"An error occurred"` without details.

Concatenate the exception message into the response body.
