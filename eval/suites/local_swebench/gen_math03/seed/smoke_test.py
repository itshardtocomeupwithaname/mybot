from weighted import weighted_score


def main():
    assert weighted_score([10, 20], [1, 0]) == 10.0
    assert weighted_score([10, 20], [1, 1]) == 15.0
    assert weighted_score([10, 20], [0, 0]) == 0, "zero weight should return 0"
    assert weighted_score([5], [1]) == 5.0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
