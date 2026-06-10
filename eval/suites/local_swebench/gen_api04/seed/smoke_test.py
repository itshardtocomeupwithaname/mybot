from pagination_links import pagination_info, paginate


def main():
    info = pagination_info(100, 1, 20)
    assert "next" in info["links"], "page 1 should have next"
    assert "prev" not in info["links"], "page 1 should NOT have prev"
    info2 = pagination_info(100, 5, 20)
    assert "prev" in info2["links"]
    assert "next" in info2["links"]
    info3 = pagination_info(100, 5, 20)
    assert "prev" in info3["links"]
    assert "next" not in info3["links"], "last page should NOT have next"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
