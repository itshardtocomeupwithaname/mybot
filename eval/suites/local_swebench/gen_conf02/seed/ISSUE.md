# Issue

The config merge function replaces entire nested dicts instead of
deep-merging them.

**Expected:** Nested keys should merge recursively, not replace.
**Bug:** `config[key] = override[key]` replaces the whole subtree.

Change to recursive merge for dict values.
