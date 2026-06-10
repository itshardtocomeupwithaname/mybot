from paginate import get_page, total_pages


def main():
    assert total_pages(10, 10) == 1
    assert total_pages(11, 10) == 2, "11 items needs 2 pages"
    assert total_pages(0, 10) == 0
    items = list(range(25))
    assert len(get_page(items, 1, 10)) == 10
    assert len(get_page(items, 3, 10)) == 5
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
