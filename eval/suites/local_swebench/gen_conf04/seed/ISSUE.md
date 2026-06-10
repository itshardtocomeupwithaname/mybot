# Issue

The configuration reader returns `None` when a key is not present,
instead of falling back to a provided default value.

**Expected:** Return the default value when key is missing.
**Bug:** `config[key]` raises KeyError when key is missing.

Use `config.get(key, default)` instead of `config[key]`.
