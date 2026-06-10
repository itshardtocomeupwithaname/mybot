# Issue

The discount is applied to the unit price before multiplying by quantity,
instead of being subtracted from the quantity * price subtotal.

**Expected:** subtotal = (qty * price) - discount
**Bug:** subtotal = qty * (price - discount)

Fix the order of operations so the discount is subtracted from the total,
not from the unit price.
