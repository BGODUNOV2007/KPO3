"""Интеграционные тесты используют настоящий HTTP и три процесса Uvicorn."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]


class Cluster:
    def __init__(self, path):
        self.path = path
        self.processes = {}
        self.logs = {}
        self.ports = {}
        sockets = []
        try:
            for name in ("store", "analysis", "gateway"):
                sock = socket.socket()
                sock.bind(("127.0.0.1", 0))
                sockets.append(sock)
                self.ports[name] = sock.getsockname()[1]
        finally:
            for sock in sockets:
                sock.close()

    def url(self, service):
        return f"http://127.0.0.1:{self.ports[service]}"

    def start(self, service):
        env = dict(
            os.environ,
            DATA_DIR=str(self.path / service),
            STORE_URL=self.url("store"),
            ANALYSIS_URL=self.url("analysis"),
            PYTHONUNBUFFERED="1",
        )
        log = (self.path / f"{service}.log").open("a")
        self.logs[service] = log
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                f"{service}.app:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.ports[service]),
            ],
            env=env,
            cwd=ROOT,
            stdout=log,
            stderr=log,
        )
        self.processes[service] = process
        with httpx.Client(timeout=0.3, trust_env=False) as client:
            for _ in range(100):
                if process.poll() is not None:
                    break
                try:
                    if client.get(self.url(service) + "/health").status_code == 200:
                        return
                except httpx.RequestError:
                    pass
                time.sleep(0.1)
        raise RuntimeError(f"{service} не стартовал: " + (self.path / f"{service}.log").read_text())

    def stop(self, service):
        process = self.processes.pop(service, None)
        if process:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            self.logs.pop(service).close()

    def close(self):
        for service in list(self.processes):
            self.stop(service)


@pytest.fixture(scope="module")
def cluster(tmp_path_factory):
    instance = Cluster(tmp_path_factory.mktemp("cluster"))
    try:
        for service in ("store", "analysis", "gateway"):
            instance.start(service)
        yield instance
    finally:
        instance.close()


@pytest.fixture
def client(cluster):
    with httpx.Client(base_url=cluster.url("gateway"), timeout=30, trust_env=False) as client:
        yield client
