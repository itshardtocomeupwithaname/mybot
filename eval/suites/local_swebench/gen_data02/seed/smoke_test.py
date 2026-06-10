from group import count_by, group_by


def main():
    items = [
        {"cat": "fruit", "name": "apple"},
        {"cat": None, "name": "unknown1"},
        {"cat": "fruit", "name": "banana"},
        {"cat": None, "name": "unknown2"},
    ]
    groups = group_by(items, lambda x: x["cat"])
    assert len(groups.get("fruit", [])) == 2
    assert len(groups.get(None, [])) == 2, "None-keyed items must be grouped"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
