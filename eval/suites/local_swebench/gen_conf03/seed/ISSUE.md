# Issue

The flag parser treats `--no-flag` as a separate flag instead of
setting `flag` to `False`.

**Expected:** `--no-debug` sets `debug = False`.
**Bug:** Creates `no_debug = True`.

Strip the `no-` prefix and set the original key to False.
