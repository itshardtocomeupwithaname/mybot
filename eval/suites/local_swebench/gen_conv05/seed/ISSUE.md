# Issue

The date formatter always uses UTC but does not properly convert
timezone-aware datetime objects.

**Expected:** Convert to UTC before formatting, regardless of input timezone.
**Bug:** Uses `.astimezone(None)` which returns local time.

Use `.astimezone(datetime.timezone.utc)` explicitly.
