def to_csv_row(values):
    return ",".join(str(v) for v in values)


def to_csv(rows, header=None):
    lines = []
    if header:
        lines.append(to_csv_row(header))
    for row in rows:
        lines.append(to_csv_row(row))
    return "\n".join(lines)
