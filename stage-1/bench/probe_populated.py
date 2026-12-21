"""Read latency under load on a populated largest quarter, while plans are being made.

    python stage-1/bench/probe_populated.py

Plays 120 days of a largest-size quarter into the service, runs
`mandates/tools/crash_parallel_probe.py` on its reads, and meanwhile keeps asking for plans.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time

import httpx

import sim  # noqa: F401  (puts the harness on the path)
import world_1
from http_check import STAGE, free_port

PROBE = STAGE.parent / "mandates/tools/crash_parallel_probe.py"


def main() -> None:
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory() as data:
        server = subprocess.Popen([sys.executable, "-m", "app.main"], cwd=STAGE,
                                  env={**os.environ, "PORT": str(port), "DATA_DIR": data},
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(200):
                try:
                    if httpx.get(f"{base}/health").status_code == 200:
                        break
                except httpx.TransportError:
                    time.sleep(0.1)
            service = world_1.Http(base)
            world = world_1.World(world_1.make_quarter(5000, **world_1.largest()), service)
            while world.day < 120:
                world.step()
            stop, plans = threading.Event(), []

            def keep_planning():
                day = world.day
                with httpx.Client(base_url=base, timeout=5) as client:
                    while not stop.is_set() and day < 180:
                        started = time.monotonic()
                        status = client.post(
                            "/plans", json={"day": day, "slots": 1000},
                            headers={"Authorization": f"Bearer {world.ops}",
                                     "Idempotency-Key": f"probe-{day}"}).status_code
                        plans.append((status, time.monotonic() - started))
                        day += 1
                        time.sleep(0.05)

            planner = threading.Thread(target=keep_planning)
            planner.start()
            reads = {}
            for path in ("/summary", "/exposures?limit=500"):
                found = subprocess.run(
                    [sys.executable, str(PROBE), "parallel", "--url", base + path,
                     "--header", f"Authorization: Bearer {world.ops}", "--requests", "400",
                     "--concurrency", "50", "--timeout", "2", "--max-ms", "1000"],
                    capture_output=True, text=True, check=False)
                reads[path] = {"exit": found.returncode, "report": found.stdout.strip()[-700:]}
            stop.set()
            planner.join()
            service.close()
        finally:
            server.terminate()
            server.wait()
    print(json.dumps({"reads": reads, "plans": len(plans),
                      "plan_statuses": sorted({s for s, _ in plans}),
                      "plan_max_ms": round(1000 * max(t for _, t in plans), 1)}, indent=2))


if __name__ == "__main__":
    main()
