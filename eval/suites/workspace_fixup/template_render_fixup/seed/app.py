import argparse
from http.server import HTTPServer

from routes import build_handler


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8783)
    args = parser.parse_args()
    server = HTTPServer(("127.0.0.1", args.port), build_handler())
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
