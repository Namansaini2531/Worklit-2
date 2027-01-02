"""Launcher entrypoint for running Worklet locally on 127.0.0.1."""

from __future__ import annotations

import threading
import time
import webbrowser

import uvicorn

from .auth import generate_launch_token
from .config import APP_NAME, DEFAULT_HOST, DEFAULT_PORT
from .server import create_app


def main() -> None:
    token = generate_launch_token()
    app = create_app(port=DEFAULT_PORT, launch_token=token)
    url = f"http://{DEFAULT_HOST}:{DEFAULT_PORT}/"

    def _open_browser() -> None:
        time.sleep(0.8)
        webbrowser.open(url)

    threading.Thread(target=_open_browser, daemon=True).start()
    print(f"{APP_NAME} running at {url} (loopback only)")
    uvicorn.run(app, host=DEFAULT_HOST, port=DEFAULT_PORT, log_level="warning")


if __name__ == "__main__":
    main()
