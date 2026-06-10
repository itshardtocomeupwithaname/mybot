# Issue

The tax rate is applied to the pre-discount amount, meaning discounts
are not tax-advantaged as they should be.

**Expected:** tax = (subtotal - discount) * tax_rate
**Bug:** tax = subtotal * tax_rate (discount not subtracted before tax)

Move the discount subtraction before the tax calculation.
