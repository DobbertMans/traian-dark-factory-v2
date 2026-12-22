"""Play whole quarters against the real service over HTTP with the harness's simulator and audit.

    python stage-4/bench/http_check.py 5000:standard:default 5000:shared:largest

Starts one service process per quarter on a free port, with an empty data directory. The
audit includes world_4's reads of the past, and of what was known then.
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
import world_4

STAGE = pathlib.Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def check(seed: int, profile: str, size: str) -> dict:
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
            service = world_4.Http(base)
            plan_seconds: list[float] = []
            post = service.post

            def timed(path, token, body, key):
                started = time.monotonic()
                answer = post(path, token, body, key)
                if path == "/plans":
                    plan_seconds.append(time.monotonic() - started)
                return answer

            service.post = timed
            world = world_4.World(sim.quarter_of(seed, profile, size), service)
            broke = None
            try:
                world.play()
                world_4.audit(world)
            except world_4.WorldError as error:
                broke = str(error)[:300]
            service.close()
        finally:
            server.terminate()
            server.wait()
    ordered = sorted(plan_seconds)
    in_process = sim.play(seed, profile, size, FAMILIES["bundle"]())["loss"]
    return {"seed": seed, "profile": profile, "size": size, "broke": broke, "loss": world.result.loss,
            "same_loss_as_in_process": world.result.loss == in_process,
            "calls": service.calls, "slowest_request_ms": round(1000 * service.slowest, 1),
            "plan_request_ms_p50": round(1000 * ordered[len(ordered) // 2], 1),
            "plan_request_ms_p99": round(1000 * ordered[int(0.99 * len(ordered))], 1)}


if __name__ == "__main__":
    for spec in sys.argv[1:] or ["5000:standard:default"]:
        seed, profile, size = spec.split(":")
        print(json.dumps(check(int(seed), profile, size)), flush=True)
