# Issue

The config loader uses `.` as a key separator in env var names,
but environment variables cannot contain dots on some systems.

**Expected:** Support both `__` (double underscore) and `.` as separators.
**Bug:** Only splits on `.`.

Also split on `__` before trying dot notation.
