# Expose `FunctionAuth` in `__all__`

Repository: encode/httpx
PR: #3699
Base ref: master

## Problem Description

# Summary

Just adding `FunctionAuth` to `httpx._auth`'s `__all__` so it can be imported as `httpx.FunctionAuth`.

(Note this just seems to be an omission in https://github.com/encode/httpx/pull/3106)

# Checklist

- [x] I understand that this PR may be closed in case there was no previous discussion. (This doesn't apply to typos!)
- [ ] ~I've added a test for each change that was introduced, and I tried as much as possible to make a single atomic change.~
  - `tests/test_exported_members.py:test_exported_members` covers this
- [ ] ~I've updated the documentation accordingly.~
  - Also didn't seem worth documenting 🤷‍♂️

## Relevant Source Files

- `httpx/__init__.py`
- `httpx/_auth.py`
