from __future__ import annotations

import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import os


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the generated GitHub Pages site locally")
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    site = Path(__file__).resolve().parents[1] / "_site"
    os.chdir(site)

    class Handler(SimpleHTTPRequestHandler):
        extensions_map = {
            **SimpleHTTPRequestHandler.extensions_map,
            ".mjs": "application/javascript",
            ".wasm": "application/wasm",
            ".onnx": "application/octet-stream",
        }

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Serving {site} at http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
