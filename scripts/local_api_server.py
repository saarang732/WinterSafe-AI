"""
WinterSafe AI local HTTP development server.

Uses the existing Lambda API handler and MemoryStore.
No AWS credentials or cloud infrastructure required.

Run from repository root:
    python -m scripts.local_api_server
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

from backend import app
from backend.store import MemoryStore


# Always use isolated local storage.
app.STORE = MemoryStore()


class WinterSafeHandler(BaseHTTPRequestHandler):

    def handle_request(self):

        try:
            content_length = int(
                self.headers.get("Content-Length", 0)
            )

            raw_body = (
                self.rfile.read(content_length).decode("utf-8")
                if content_length
                else None
            )

            event = {
                "rawPath": urlsplit(self.path).path,
                "requestContext": {
                    "http": {
                        "method": self.command
                    }
                },
                "headers": dict(self.headers.items()),
                "body": raw_body,
            }

            response = app.handler(event, None)

            status = response.get("statusCode", 500)

            body = response.get("body", "")

            if not isinstance(body, str):
                body = json.dumps(body)

            encoded = (
                b""
                if status == 204
                else body.encode("utf-8")
            )

            self.send_response(status)

            for key, value in response.get(
                "headers", {}
            ).items():
                self.send_header(key, str(value))

            self.send_header(
                "Content-Length",
                str(len(encoded)),
            )

            self.end_headers()

            if encoded:
                self.wfile.write(encoded)

        except Exception as exc:

            print(
                f"[ERROR] {type(exc).__name__}: {exc}"
            )

            encoded = json.dumps({
                "error": "internal_server_error"
            }).encode("utf-8")

            self.send_response(500)

            self.send_header(
                "Content-Type",
                "application/json",
            )

            self.send_header(
                "Access-Control-Allow-Origin",
                "*",
            )

            self.send_header(
                "Content-Length",
                str(len(encoded)),
            )

            self.end_headers()

            self.wfile.write(encoded)

    def do_GET(self):
        self.handle_request()

    def do_POST(self):
        self.handle_request()

    def do_OPTIONS(self):
        self.handle_request()


def main():

    parser = argparse.ArgumentParser(
        description="WinterSafe local API server"
    )

    parser.add_argument(
        "--host",
        default="127.0.0.1",
    )

    parser.add_argument(
        "--port",
        type=int,
        default=8000,
    )

    args = parser.parse_args()

    server = HTTPServer(
        (args.host, args.port),
        WinterSafeHandler,
    )

    print("=" * 60)
    print("WINTERSAFE AI - LOCAL API SERVER")
    print("=" * 60)
    print(f"URL: http://{args.host}:{args.port}")
    print("Storage: MemoryStore")
    print("AWS credentials: Not required")
    print("Dataset: Synthetic")
    print("Press Ctrl+C to stop.")
    print("=" * 60)

    try:
        server.serve_forever()

    except KeyboardInterrupt:
        print("\nStopping local server...")

    finally:
        server.server_close()


if __name__ == "__main__":
    main()