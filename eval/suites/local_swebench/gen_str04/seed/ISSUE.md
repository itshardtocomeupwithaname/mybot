# Issue

The truncation function cuts text at exactly max_len characters,
even if it splits a word in the middle.

**Expected:** Truncate at the last space before max_len, and append "...".
**Bug:** `text[:max_len]` splits words.

Find the last space within max_len and cut there.
