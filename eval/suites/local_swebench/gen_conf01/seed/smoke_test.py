import os
from env_loader import from_env


def main():
    os.environ["MYAPP_DB__HOST"] = "localhost"
    os.environ["MYAPP_DB__PORT"] = "5432"
    os.environ["MYAPP_DEBUG"] = "true"
    config = from_env("MYAPP_")
    assert config.get("db", {}).get("host") == "localhost", "should parse __ as nesting"
    assert config.get("db", {}).get("port") == "5432"
    assert config.get("debug") == "true"
    del os.environ["MYAPP_DB__HOST"]
    del os.environ["MYAPP_DB__PORT"]
    del os.environ["MYAPP_DEBUG"]
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
