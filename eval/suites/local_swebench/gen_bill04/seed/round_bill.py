def line_total(line):
    qty = line.get("quantity", 0)
    price = float(line.get("unit_price", 0))
    return qty * price


def invoice_total(lines):
    total = sum(line_total(l) for l in lines)
    return total
