def line_total(line):
    qty = line.get("quantity", 0)
    price = float(line.get("unit_price", 0))
    discount = float(line.get("discount", 0))
    tax_rate = float(line.get("tax_rate", 0))

    subtotal = qty * price
    tax = subtotal * tax_rate
    total = subtotal - discount + tax
    return round(total, 2)
