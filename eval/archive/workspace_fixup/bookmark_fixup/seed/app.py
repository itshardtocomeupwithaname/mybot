from __future__ import annotations

import argparse
from http.server import HTTPServer

from routes import BookmarkHandler


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8775)
    args = parser.parse_args()
    server = HTTPServer(("127.0.0.1", args.port), BookmarkHandler)
    server.serve_forever()


if __name__ == "__main__":
    main()
