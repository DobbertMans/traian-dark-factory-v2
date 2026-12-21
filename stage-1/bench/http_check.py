"""Play whole quarters against the real service over HTTP with the harness's simulator and audit.

    python stage-1/bench/http_check.py 5000:default 5000:largest

Starts one service process per quarter on a free port, with an empty data directory.
"""
from __future__ import annotations

import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time

import httpx

import sim
from families import FAMILIES
import world_1

STAGE = pathlib.Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def check(seed: int, profile: str) -> dict:
    port = free_port()
    with tempfile.TemporaryDirectory() as data:
        server = subprocess.Popen([sys.executable, "-m", "app.main"], cwd=STAGE,
                                  env={**os.environ, "PORT": str(port), "DATA_DIR": data},
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            base = f"http://127.0.0.1:{port}"
            for _ in range(200):
                try:
                    if httpx.get(f"{base}/health").status_code == 200:
                        break
                except httpx.TransportError:
                    time.sleep(0.1)
            service = world_1.Http(base)
            plan_seconds: list[float] = []
            post = service.post

            def timed(path, token, body, key):
                started = time.monotonic()
                answer = post(path, token, body, key)
                if path == "/plans":
                    plan_seconds.append(time.monotonic() - started)
                return answer

            service.post = timed
            sizes = world_1.largest() if profile == "largest" else {}
            world = world_1.World(world_1.make_quarter(seed, **sizes), service)
            broke = None
            try:
                world.play()
                world_1.audit(world)
            except world_1.WorldError as error:
                broke = str(error)[:300]
            service.close()
        finally:
            server.terminate()
            server.wait()
    ordered = sorted(plan_seconds)
    in_process = sim.play(seed, profile, FAMILIES["best"]())["loss"]
    return {"seed": seed, "profile": profile, "broke": broke, "loss": world.result.loss,
            "same_loss_as_in_process": world.result.loss == in_process,
            "calls": service.calls, "slowest_request_ms": round(1000 * service.slowest, 1),
            "plan_request_ms_p50": round(1000 * ordered[len(ordered) // 2], 1),
            "plan_request_ms_p99": round(1000 * ordered[int(0.99 * len(ordered))], 1)}


if __name__ == "__main__":
    for spec in sys.argv[1:] or ["5000:default"]:
        seed, profile = spec.split(":")
        print(json.dumps(check(int(seed), profile)), flush=True)
