def line_total(line):
    qty = line.get("quantity", 0)
    price = float(line.get("unit_price", 0))
    discount = float(line.get("discount", 0))
    tax = float(line.get("tax_rate", 0))

    subtotal = qty * (price - discount)
    return round(subtotal * (1 + tax), 2)


def invoice_total(lines):
    return round(sum(line_total(l) for l in lines), 2)
