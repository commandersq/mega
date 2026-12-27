from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
children: list[subprocess.Popen] = []
stopping = False


def request_shutdown(signum: int, frame: object) -> None:
    global stopping
    stopping = True


def stop_children() -> None:
    for child in children:
        if child.poll() is None:
            child.terminate()

    deadline = time.monotonic() + 20
    for child in children:
        if child.poll() is None:
            remaining = max(0.1, deadline - time.monotonic())
            try:
                child.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def main() -> int:
    if not os.environ.get("DARKGAP_DATABASE_URL"):
        print("DARKGAP_DATABASE_URL is missing; DarkGap will not use the Mega database.", flush=True)
        return 1

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)

    web_env = os.environ.copy()
    web_env["DATABASE_URL"] = web_env["DARKGAP_DATABASE_URL"]

    print("Starting DarkGap web server...", flush=True)
    web = subprocess.Popen(
        ["node", "server.js"],
        cwd=ROOT / "darkgap",
        env=web_env,
    )
    children.append(web)

    print("Starting Mega Bot...", flush=True)
    bot = subprocess.Popen(
        [sys.executable, "main.py"],
        cwd=ROOT,
        env=os.environ.copy(),
    )
    children.append(bot)

    try:
        while not stopping:
            for name, child in (("DarkGap", web), ("Mega Bot", bot)):
                code = child.poll()
                if code is not None:
                    print(f"{name} exited unexpectedly with code {code}. Stopping both processes.", flush=True)
                    return code if code != 0 else 1
            time.sleep(1)
        return 0
    finally:
        stop_children()


if __name__ == "__main__":
    raise SystemExit(main())
