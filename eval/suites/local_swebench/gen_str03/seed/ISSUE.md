# Issue

The slug generator leaves accented characters unchanged instead of
transliterating them to ASCII equivalents.

**Expected:** "café" -> "cafe", "ñoño" -> "nono"
**Bug:** Accented chars passed through without normalization.

Use unicodedata.normalize + ASCII fallback.
