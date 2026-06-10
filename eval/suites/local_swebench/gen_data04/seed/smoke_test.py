from topk import bottom_k, top_k


def main():
    items = [5, 3, 5, 1, 4]
    result = top_k(items, lambda x: x, 2)
    assert len(result) >= 2, "should include all ties: 5 appears twice"
    assert all(x >= 4 for x in result)
    result2 = bottom_k(items, lambda x: x, 2)
    assert len(result2) >= 2
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
