def line_total(line):
    qty = abs(line.get("quantity", 0))
    price = float(line.get("unit_price", 0))
    return round(qty * price, 2)


def invoice_total(lines):
    return round(sum(line_total(l) for l in lines), 2)
