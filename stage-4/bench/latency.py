"""Plan latency of the service's planner (clock guard on) over whole harness quarters.

    python stage-4/bench/latency.py [PROCESSES]

Held-out seeds 5000-5004, every profile, both sizes, a few processes at a time so that they
do not starve each other. Wall time also counts whatever else the machine is doing, so CPU
time is reported beside it.
"""
from __future__ import annotations

import json
import multiprocessing
import sys
import time

import sim  # noqa: I001  (first: it puts the stage's app on the path)
from app.planner_lib.policy import plan


def _one(job):
    seed, profile, size = job
    seen = []

    def planner(snapshot, day, slots):
        wall, cpu = time.perf_counter(), time.process_time()
        chosen = plan(snapshot, day, slots)
        seen.append((time.perf_counter() - wall, time.process_time() - cpu))
        return chosen

    sim.play(seed, profile, size, planner)
    return size, seen


def main() -> None:
    jobs = [(seed, profile, size) for seed in range(5000, 5005) for profile in sim.PROFILES
            for size in ("default", "largest")]
    with multiprocessing.Pool(int(sys.argv[1]) if len(sys.argv) > 1 else 2) as pool:
        rows = pool.map(_one, jobs, chunksize=1)
    out = {}
    for size in ("default", "largest"):
        for name, column in (("wall", 0), ("cpu", 1)):
            ordered = sorted(t[column] for s, seen in rows if s == size for t in seen)
            out[f"{size}_{name}_ms"] = {
                "plans": len(ordered), "p50": round(1000 * ordered[len(ordered) // 2], 1),
                "p99": round(1000 * ordered[int(0.99 * len(ordered))], 1),
                "max": round(1000 * ordered[-1], 1)}
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
