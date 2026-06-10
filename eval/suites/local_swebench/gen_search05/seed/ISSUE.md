# Issue

The boolean search parser treats `NOT` as a regular word instead of
as a negation operator.

**Expected:** Items matching the negated term should be excluded.
**Bug:** "NOT term" includes items containing "term".

Parse NOT as a prefix operator that negates the next term.
