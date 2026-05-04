from __future__ import annotations

import argparse
from http.server import HTTPServer

from routes import ContactsHandler


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8784)
    args = parser.parse_args()
    server = HTTPServer(("127.0.0.1", args.port), ContactsHandler)
    server.serve_forever()


if __name__ == "__main__":
    main()
