def parse_line(line):
    return line.split(",")


def parse_csv(text):
    lines = text.strip().split("\n")
    return [parse_line(l) for l in lines if l.strip()]
