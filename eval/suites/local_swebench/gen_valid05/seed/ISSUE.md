# Issue

The simple JSON schema validator does not check field types,
so a string value is accepted where a number is expected.

**Expected:** Validate both presence and type.
**Bug:** Only checks key presence (`key in data`).

Add type checking with `isinstance()`.
