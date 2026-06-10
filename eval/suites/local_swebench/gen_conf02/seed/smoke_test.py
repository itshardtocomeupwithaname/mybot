from config_merge import merge_config


def main():
    base = {"db": {"host": "localhost", "port": 5432}, "debug": False}
    override = {"db": {"port": 8080}, "debug": True}
    merged = merge_config(base, override)
    assert merged["debug"] is True
    assert merged["db"]["host"] == "localhost", "should preserve base host"
    assert merged["db"]["port"] == 8080
    base2 = {"a": {"b": {"c": 1}}}
    override2 = {"a": {"b": {"d": 2}}}
    merged2 = merge_config(base2, override2)
    assert merged2["a"]["b"].get("c") == 1, "deep nested merge"
    assert merged2["a"]["b"].get("d") == 2
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
