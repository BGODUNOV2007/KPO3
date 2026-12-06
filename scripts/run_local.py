"""Запуск трёх отдельных процессов без Docker: python scripts/run_local.py."""

import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--port", type=int, default=8000, help="Gateway; Store и Analysis используют следующие два порта"
    )
    args = parser.parse_args()
    children = []

    def stop(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    try:
        for service, offset in (("store", 1), ("analysis", 2), ("gateway", 0)):
            env = dict(
                os.environ,
                DATA_DIR=str(ROOT / "data" / service),
                STORE_URL=f"http://127.0.0.1:{args.port + 1}",
                ANALYSIS_URL=f"http://127.0.0.1:{args.port + 2}",
            )
            children.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        f"{service}.app:app",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(args.port + offset),
                    ],
                    cwd=ROOT,
                    env=env,
                )
            )
        print(f"ВышBuild: http://127.0.0.1:{args.port} · Swagger: /docs · Ctrl+C для остановки", flush=True)
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    sys.exit(main())
