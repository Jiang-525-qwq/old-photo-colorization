from __future__ import annotations

import os

from waitress import serve

from app import app, colorizer


if __name__ == "__main__":
    colorizer.load()
    host = os.getenv("APP_HOST", "127.0.0.1")
    port = int(os.getenv("APP_PORT", "5000"))
    print(f"拾色老照片上色系统已启动：http://{host}:{port}")
    serve(app, host=host, port=port, threads=4)
