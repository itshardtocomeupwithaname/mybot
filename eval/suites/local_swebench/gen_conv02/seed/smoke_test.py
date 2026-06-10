from csv_writer import to_csv, to_csv_row


def main():
    row = to_csv_row(["a", "b, c", "d"])
    assert ',"b, c"' in row or '"b, c"' in row, f"commas should be quoted: {row}"
    data = [["1", "hello, world", "3"], ["4", "5", "6"]]
    out = to_csv(data, header=["id", "desc", "val"])
    lines = out.split("\n")
    assert len(lines) == 3
    assert "hello, world" in lines[1]
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
